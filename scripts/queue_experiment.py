from __future__ import annotations

import argparse
import json
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pika
from sqlalchemy import select

from support.config import get_settings
from support.db import SessionLocal
from support.models import NotificationEvent, NotificationReceipt
from support.notifications import publish_event

settings = get_settings()
BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000")
EVIDENCE = Path(os.getenv("EVIDENCE_DIR", "evidence"))


def queue_depth() -> int:
    with pika.BlockingConnection(pika.URLParameters(settings.rabbitmq_url)) as connection:
        channel = connection.channel()
        queue = channel.queue_declare(queue=settings.queue_name, durable=True)
        return queue.method.message_count


def client_login() -> httpx.Client:
    client = httpx.Client(base_url=BASE_URL, timeout=60)
    response = client.post("/api/auth/login", json={"username": "demo", "password": "demo12345"})
    response.raise_for_status()
    return client


def close_new_ticket(client: httpx.Client, label: str) -> tuple[int, float]:
    suffix = f"{label}-{uuid.uuid4()}"
    created = client.post("/api/tickets", json={
        "title": f"Проверка уведомления {suffix}",
        "description": f"Заявка создана для проверки доставки egor_davydov {suffix}.",
        "category_id": 1,
    })
    created.raise_for_status()
    ticket_id = created.json()["id"]
    started = time.perf_counter_ns()
    response = client.patch(f"/api/tickets/{ticket_id}/status", json={"status": "closed"})
    elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
    response.raise_for_status()
    return ticket_id, elapsed_ms


def events_for_tickets(ticket_ids: list[int]) -> list[NotificationEvent]:
    with SessionLocal() as db:
        return list(db.scalars(select(NotificationEvent).where(NotificationEvent.ticket_id.in_(ticket_ids)).order_by(NotificationEvent.created_at)).unique())


def wait_processed(ticket_ids: list[int], timeout: float = 30) -> list[NotificationEvent]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        events = events_for_tickets(ticket_ids)
        if len(events) == len(ticket_ids) and all(event.processed_at is not None for event in events):
            return events
        time.sleep(0.05)
    raise TimeoutError(f"Notifications not processed: {ticket_ids}")


def percentile(values, p):
    values = sorted(values)
    if not values:
        return None
    index = round((len(values) - 1) * p)
    return values[index]


def delivery_records(label: str, ticket_ids: list[int], response_times: list[float], wait: bool) -> dict:
    events = wait_processed(ticket_ids) if wait else events_for_tickets(ticket_ids)
    completion_times = [
        (event.processed_at - event.created_at).total_seconds() * 1000
        for event in events if event.processed_at is not None
    ]
    receipts = []
    with SessionLocal() as db:
        for event in events:
            receipt = db.scalar(select(NotificationReceipt).where(NotificationReceipt.event_id == event.event_id))
            if receipt:
                safe_id = receipt.message_id.strip("<>").replace("/", "_").replace("\\", "_")
                receipts.append({
                    "event_id": str(event.event_id),
                    "message_id": receipt.message_id,
                    "smtp_file_exists": (EVIDENCE / "mailbox" / f"{safe_id}.json").exists(),
                })
    return {
        "stage": label,
        "measured_at": datetime.now(timezone.utc).isoformat(),
        "notification_mode": settings.notification_mode,
        "ticket_ids": ticket_ids,
        "event_ids": [str(event.event_id) for event in events],
        "http_response_ms": response_times,
        "http_p50_ms": percentile(response_times, 0.5),
        "http_p95_ms": percentile(response_times, 0.95),
        "notification_completion_ms": completion_times,
        "notification_p50_ms": percentile(completion_times, 0.5),
        "notification_p95_ms": percentile(completion_times, 0.95),
        "events": len(events),
        "processed_events": len(completion_times),
        "receipts": receipts,
        "queue_depth_after": queue_depth(),
    }


def save(name: str, data: dict) -> None:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    path = EVIDENCE / f"queue_{name}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(data, ensure_ascii=False, indent=2))
    print(path)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["sync", "queue_live", "accumulate", "drain", "duplicate"], required=True)
    parser.add_argument("--count", type=int, default=5)
    args = parser.parse_args()
    if args.stage in {"sync", "queue_live", "accumulate"}:
        client = client_login()
        try:
            ticket_ids, response_times = [], []
            for _ in range(args.count):
                ticket_id, elapsed = close_new_ticket(client, args.stage)
                ticket_ids.append(ticket_id)
                response_times.append(elapsed)
        finally:
            client.close()
        data = delivery_records(args.stage, ticket_ids, response_times, wait=args.stage != "accumulate")
        if args.stage == "accumulate":
            data["queue_depth_while_worker_stopped"] = queue_depth()
            data["worker_state"] = "stopped"
        save(args.stage, data)
        return

    previous_path = EVIDENCE / "queue_accumulate.json"
    previous = json.loads(previous_path.read_text(encoding="utf-8"))
    ticket_ids = previous["ticket_ids"]
    if args.stage == "drain":
        started = time.monotonic()
        events = wait_processed(ticket_ids, timeout=60)
        data = {
            "stage": "drain",
            "measured_at": datetime.now(timezone.utc).isoformat(),
            "ticket_ids": ticket_ids,
            "event_ids": [str(event.event_id) for event in events],
            "wait_after_worker_start_ms": (time.monotonic() - started) * 1000,
            "processed_events": sum(event.processed_at is not None for event in events),
            "delivery_counts": [event.delivery_count for event in events],
            "completion_ms_including_downtime": [(event.processed_at - event.created_at).total_seconds() * 1000 for event in events],
            "queue_depth_after": queue_depth(),
        }
        save("drain", data)
        return

    event_id = uuid.UUID(previous["event_ids"][0])
    before = events_for_tickets([ticket_ids[0]])[0]
    with SessionLocal() as db:
        receipts_before = db.scalar(select(NotificationReceipt).where(NotificationReceipt.event_id == event_id))
    publish_event(event_id)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        after = events_for_tickets([ticket_ids[0]])[0]
        if after.delivery_count > before.delivery_count:
            break
        time.sleep(0.05)
    else:
        raise TimeoutError("Duplicate delivery was not observed")
    with SessionLocal() as db:
        receipts_after = db.scalar(select(NotificationReceipt).where(NotificationReceipt.event_id == event_id))
    data = {
        "stage": "duplicate",
        "event_id": str(event_id),
        "delivery_count_before": before.delivery_count,
        "delivery_count_after": after.delivery_count,
        "receipt_count_before": 1 if receipts_before else 0,
        "receipt_count_after": 1 if receipts_after else 0,
        "same_message_id": receipts_before.message_id == receipts_after.message_id,
        "queue_depth_after": queue_depth(),
        "measured_at": datetime.now(timezone.utc).isoformat(),
    }
    save("duplicate", data)


if __name__ == "__main__":
    main()
