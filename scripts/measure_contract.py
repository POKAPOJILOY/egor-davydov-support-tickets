from __future__ import annotations

import argparse
import json
import math
import os
import platform
import statistics
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import psutil


def percentile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * p
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def code_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    except (OSError, subprocess.SubprocessError):
        return os.getenv("CODE_COMMIT", "unknown")


def main() -> None:
    parser = argparse.ArgumentParser(description="Измерение всех операций контракта после прогрева")
    parser.add_argument("--label", required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--repetitions", type=int, default=20)
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--ticket-id", type=int, default=1)
    args = parser.parse_args()
    if args.repetitions < 20:
        parser.error("По методичке требуется не менее 20 повторений")

    evidence = Path(os.getenv("EVIDENCE_DIR", "evidence"))
    evidence.mkdir(parents=True, exist_ok=True)
    result = {
        "label": args.label,
        "measured_at": datetime.now(timezone.utc).isoformat(),
        "base_url": args.base_url,
        "account": "demo",
        "warmup": args.warmup,
        "repetitions": args.repetitions,
        "code_commit": code_commit(),
        "system": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "logical_cpu": os.cpu_count(),
            "memory_bytes": psutil.virtual_memory().total,
        },
        "operations": {},
    }

    with httpx.Client(base_url=args.base_url, timeout=120) as client:
        login = client.post("/api/auth/login", json={"username": "demo", "password": "demo12345"})
        login.raise_for_status()
        open_response = client.get("/api/tickets", params={"status": "in_work", "page": 1, "page_size": 1})
        open_response.raise_for_status()
        items = open_response.json()["items"]
        if not items:
            open_response = client.get("/api/tickets", params={"status": "new", "page": 1, "page_size": 1})
            open_response.raise_for_status()
            items = open_response.json()["items"]
        if not items:
            raise RuntimeError("Для измерения комментария и статуса нужна открытая заявка")
        open_ticket_id = items[0]["id"]
        result["open_ticket_id"] = open_ticket_id

        operations = {
            "auth_me": ("GET", "/api/auth/me", None, 200),
            "categories": ("GET", "/api/categories", None, 200),
            "ticket_list": ("GET", "/api/tickets?page=1&page_size=20", None, 200),
            "ticket_create": ("POST", "/api/tickets", "create", 201),
            "ticket_card": ("GET", f"/api/tickets/{args.ticket_id}", None, 200),
            "comment_create": ("POST", f"/api/tickets/{open_ticket_id}/comments", "comment", 201),
            "status_update": ("PATCH", f"/api/tickets/{open_ticket_id}/status", "status", 200),
            "category_summary": ("GET", "/api/summary", None, 200),
            "health": ("GET", "/api/health", None, 200),
            "login": ("POST", "/api/auth/login", "login", 200),
        }
        for name, (method, path, body_kind, expected) in operations.items():
            def call(iteration: int):
                body = None
                if body_kind == "create":
                    body = {
                        "title": f"egor_davydov замер {args.label} {iteration}",
                        "description": f"Контрольная запись серии {args.label}, повтор {iteration}.",
                        "category_id": 1,
                    }
                elif body_kind == "comment":
                    body = {"body": f"egor_davydov контрольный комментарий {args.label} {iteration}"}
                elif body_kind == "status":
                    body = {"status": "in_work"}
                elif body_kind == "login":
                    body = {"username": "demo", "password": "demo12345"}
                return client.request(method, path, json=body)

            for iteration in range(args.warmup):
                response = call(f"warmup-{iteration}")
                if response.status_code != expected:
                    raise RuntimeError(f"{name} warmup: {response.status_code} {response.text}")
            samples = []
            status_codes = []
            for iteration in range(args.repetitions):
                started = time.perf_counter_ns()
                response = call(iteration)
                elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
                if response.status_code != expected:
                    raise RuntimeError(f"{name}: {response.status_code} {response.text}")
                samples.append(elapsed_ms)
                status_codes.append(response.status_code)
            result["operations"][name] = {
                "method": method,
                "path": path,
                "expected_status": expected,
                "samples_ms": samples,
                "p50_ms": percentile(samples, 0.50),
                "p95_ms": percentile(samples, 0.95),
                "max_ms": max(samples),
                "mean_ms": statistics.mean(samples),
                "min_ms": min(samples),
                "status_codes": status_codes,
            }
            print(f"{args.label} {name}: p50={result['operations'][name]['p50_ms']:.2f} ms, p95={result['operations'][name]['p95_ms']:.2f} ms, max={max(samples):.2f} ms")

        # Перед каждым logout выполняется вход, но его время в выборку не входит.
        for iteration in range(args.warmup + args.repetitions):
            client.post("/api/auth/login", json={"username": "demo", "password": "demo12345"}).raise_for_status()
            started = time.perf_counter_ns()
            response = client.post("/api/auth/logout")
            elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
            if response.status_code != 204:
                raise RuntimeError(f"logout: {response.status_code} {response.text}")
            if iteration >= args.warmup:
                result["operations"].setdefault("logout", {
                    "method": "POST", "path": "/api/auth/logout", "expected_status": 204,
                    "samples_ms": [], "status_codes": [],
                })
                result["operations"]["logout"]["samples_ms"].append(elapsed_ms)
                result["operations"]["logout"]["status_codes"].append(response.status_code)
        samples = result["operations"]["logout"]["samples_ms"]
        result["operations"]["logout"].update({
            "p50_ms": percentile(samples, 0.50), "p95_ms": percentile(samples, 0.95),
            "max_ms": max(samples), "mean_ms": statistics.mean(samples), "min_ms": min(samples),
        })
        print(f"{args.label} logout: p50={result['operations']['logout']['p50_ms']:.2f} ms, p95={result['operations']['logout']['p95_ms']:.2f} ms, max={max(samples):.2f} ms")

    result["records_added_by_measurement"] = {"tickets": args.repetitions + args.warmup, "comments": args.repetitions + args.warmup}
    output = evidence / f"contract_{args.label}.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
