from __future__ import annotations

import argparse
import json
import math
import os
import platform
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx


def percentile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * p
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--repetitions", type=int, default=20)
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--ticket-id", type=int, default=1)
    args = parser.parse_args()
    evidence = Path(os.getenv("EVIDENCE_DIR", "evidence"))
    evidence.mkdir(parents=True, exist_ok=True)
    operations = {
        "ticket_list": ("GET", "/api/tickets?page=1&page_size=20"),
        "ticket_card": ("GET", f"/api/tickets/{args.ticket_id}"),
        "category_summary": ("GET", "/api/summary"),
    }
    result = {
        "label": args.label,
        "measured_at": datetime.now(timezone.utc).isoformat(),
        "base_url": args.base_url,
        "account": "demo",
        "warmup": args.warmup,
        "repetitions": args.repetitions,
        "system": {"platform": platform.platform(), "python": platform.python_version(), "logical_cpu": os.cpu_count()},
        "operations": {},
    }
    with httpx.Client(base_url=args.base_url, timeout=120) as client:
        login = client.post("/api/auth/login", json={"username": "demo", "password": "demo12345"})
        login.raise_for_status()
        health = client.get("/api/health")
        health.raise_for_status()
        result["health"] = health.json()
        for name, (method, path) in operations.items():
            for _ in range(args.warmup):
                response = client.request(method, path)
                response.raise_for_status()
            samples = []
            status_codes = []
            for _ in range(args.repetitions):
                started = time.perf_counter_ns()
                response = client.request(method, path)
                elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
                response.raise_for_status()
                samples.append(elapsed_ms)
                status_codes.append(response.status_code)
            result["operations"][name] = {
                "method": method,
                "path": path,
                "samples_ms": samples,
                "p50_ms": percentile(samples, 0.50),
                "p95_ms": percentile(samples, 0.95),
                "max_ms": max(samples),
                "mean_ms": statistics.mean(samples),
                "min_ms": min(samples),
                "status_codes": status_codes,
            }
            print(f"{args.label} {name}: p50={result['operations'][name]['p50_ms']:.2f} ms, p95={result['operations'][name]['p95_ms']:.2f} ms, max={max(samples):.2f} ms")
    output = evidence / f"initial_{args.label}.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
