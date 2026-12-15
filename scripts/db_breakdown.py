from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import event, select

from support.db import SessionLocal, engine
from support.models import User
from support.service import list_tickets, summary_grouped, summary_naive


def percentile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * p
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] if lower == upper else ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    except (OSError, subprocess.SubprocessError):
        return os.getenv("CODE_COMMIT", "unknown")


def main() -> None:
    parser = argparse.ArgumentParser(description="Разложение времени выбранных операций между PostgreSQL и приложением")
    parser.add_argument("--label", required=True)
    parser.add_argument("--strategy", choices=["naive", "grouped"], required=True)
    parser.add_argument("--repetitions", type=int, default=20)
    parser.add_argument("--warmup", type=int, default=3)
    args = parser.parse_args()
    if args.repetitions < 20:
        parser.error("По методичке требуется не менее 20 повторений")

    measurements = []
    current = None

    def before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
        if current is not None:
            current["started"] = time.perf_counter_ns()

    def after_cursor_execute(conn, cursor, statement, parameters, context, executemany):
        if current is not None and current.get("started") is not None:
            current["db_ms"] += (time.perf_counter_ns() - current["started"]) / 1_000_000
            current["queries"] += 1
            current["started"] = None

    event.listen(engine, "before_cursor_execute", before_cursor_execute)
    event.listen(engine, "after_cursor_execute", after_cursor_execute)
    try:
        with SessionLocal() as db:
            user = db.scalar(select(User).where(User.username == "demo"))
            if user is None:
                raise RuntimeError("Сначала выполните наполнение базы")
            operations = {
                "ticket_list": lambda: list_tickets(db, user, 1, 20, None, None, None),
                "category_summary": lambda: summary_naive(db) if args.strategy == "naive" else summary_grouped(db),
            }
            output = {"label": args.label, "strategy": args.strategy, "code_commit": commit(), "measured_at": datetime.now(timezone.utc).isoformat(), "repetitions": args.repetitions, "warmup": args.warmup, "operations": {}}
            for name, operation in operations.items():
                for _ in range(args.warmup):
                    operation()
                    db.rollback()
                calls = []
                for _ in range(args.repetitions):
                    current = {"started": None, "db_ms": 0.0, "queries": 0}
                    started = time.perf_counter_ns()
                    response = operation()
                    total_ms = (time.perf_counter_ns() - started) / 1_000_000
                    current["total_ms"] = total_ms
                    current["application_ms"] = total_ms - current["db_ms"]
                    current["response_rows"] = len(response.items) if name == "ticket_list" else len(response)
                    current["control_value"] = response.total if name == "ticket_list" else sum(row["open_count"] for row in response)
                    calls.append(current)
                    db.rollback()
                current = None
                output["operations"][name] = {
                    "calls": calls,
                    "p50_total_ms": percentile([c["total_ms"] for c in calls], 0.50),
                    "p50_database_ms": percentile([c["db_ms"] for c in calls], 0.50),
                    "p50_application_ms": percentile([c["application_ms"] for c in calls], 0.50),
                    "p95_total_ms": percentile([c["total_ms"] for c in calls], 0.95),
                    "max_total_ms": max(c["total_ms"] for c in calls),
                    "median_queries": statistics.median(c["queries"] for c in calls),
                    "response_rows": sorted(set(c["response_rows"] for c in calls)),
                    "control_values": sorted(set(c["control_value"] for c in calls)),
                }
                print(name, json.dumps({k: v for k, v in output["operations"][name].items() if k != "calls"}, ensure_ascii=False))
    finally:
        event.remove(engine, "before_cursor_execute", before_cursor_execute)
        event.remove(engine, "after_cursor_execute", after_cursor_execute)

    evidence = Path(os.getenv("EVIDENCE_DIR", "evidence"))
    evidence.mkdir(parents=True, exist_ok=True)
    path = evidence / f"db_breakdown_{args.label}.json"
    path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
