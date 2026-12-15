from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import psycopg
import psutil


class ResourceMonitor:
    def __init__(self, app_pid: int, postgres_pid: int, database_url: str):
        self.app_pid = app_pid
        self.postgres_pid = postgres_pid
        self.database_url = database_url.replace("postgresql+psycopg://", "postgresql://")
        self.samples = []
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.process_cache = {}

    def process(self, pid: int):
        if pid not in self.process_cache:
            self.process_cache[pid] = psutil.Process(pid)
        return self.process_cache[pid]

    def processes(self, root_pid: int):
        try:
            root = self.process(root_pid)
            return [root, *(self.process(child.pid) for child in root.children(recursive=True))]
        except psutil.Error:
            return []

    @staticmethod
    def process_value(process, attribute):
        try:
            return process.cpu_percent(None) if attribute == "cpu" else process.memory_info().rss
        except psutil.Error:
            return 0

    def run(self):
        connection = psycopg.connect(self.database_url, connect_timeout=5)
        try:
            while not self.stop_event.is_set():
                row = {"at": datetime.now(timezone.utc).isoformat()}
                for name, pid in (("app", self.app_pid), ("postgres", self.postgres_pid)):
                    processes = self.processes(pid)
                    row[f"{name}_cpu_percent"] = sum(self.process_value(p, "cpu") for p in processes)
                    row[f"{name}_memory_rss_bytes"] = sum(self.process_value(p, "memory") for p in processes)
                with connection.cursor() as cursor:
                    cursor.execute("""
                        SELECT count(*) FILTER (WHERE pid <> pg_backend_pid()),
                               count(*) FILTER (WHERE state = 'active' AND pid <> pg_backend_pid())
                        FROM pg_stat_activity WHERE datname = current_database()
                    """)
                    row["total_database_connections"], row["active_database_connections"] = cursor.fetchone()
                self.samples.append(row)
                self.stop_event.wait(0.5)
        finally:
            connection.close()

    def start(self):
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        self.thread.join()

    def summary(self):
        result = {"samples": self.samples}
        for key in ("app_cpu_percent", "postgres_cpu_percent", "app_memory_rss_bytes", "postgres_memory_rss_bytes", "total_database_connections", "active_database_connections"):
            values = [s[key] for s in self.samples if key in s]
            result[key] = {"mean": statistics.mean(values) if values else None, "max": max(values) if values else None}
        return result


def metric(summary, name, value, default=None):
    return summary.get("metrics", {}).get(name, {}).get("values", {}).get(value, default)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True)
    parser.add_argument("--profile", choices=["mixed", "heavy"], default="mixed")
    parser.add_argument("--rates", type=int, nargs="+", required=True)
    parser.add_argument("--duration", default="30s")
    parser.add_argument("--max-ticket-id", type=int, default=60000)
    parser.add_argument("--app-pid", type=int, required=True)
    parser.add_argument("--postgres-pid", type=int, required=True)
    parser.add_argument("--stop-on-fail", action="store_true")
    parser.add_argument("--cooldown", type=float, default=5.0, help="Пауза после ступени для возврата к простою")
    args = parser.parse_args()
    evidence = Path(os.getenv("EVIDENCE_DIR", "evidence"))
    evidence.mkdir(parents=True, exist_ok=True)
    database_url = os.environ["DATABASE_URL"]
    k6 = os.getenv("K6_BIN", "k6")
    try:
        code_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    except (OSError, subprocess.SubprocessError):
        code_commit = os.getenv("CODE_COMMIT", "unknown")
    system = {"platform": platform.platform(), "logical_cpu": os.cpu_count(), "memory_bytes": psutil.virtual_memory().total}
    runs = []
    for rate in args.rates:
        summary_path = evidence / f"k6_{args.label}_{args.profile}_{rate}.json"
        monitor = ResourceMonitor(args.app_pid, args.postgres_pid, database_url)
        monitor.start()
        started = time.monotonic()
        env = os.environ.copy()
        env.update({
            "RATE": str(rate), "DURATION": args.duration, "PROFILE": args.profile,
            "BASE_URL": os.getenv("BASE_URL", "http://127.0.0.1:8000"),
            "MAX_TICKET_ID": str(args.max_ticket_id), "K6_SUMMARY": str(summary_path),
        })
        log_path = evidence / f"k6_{args.label}_{args.profile}_{rate}.log"
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.run([k6, "run", "load/k6.js"], env=env, stdout=log, stderr=subprocess.STDOUT)
        elapsed = time.monotonic() - started
        monitor.stop()
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        run = {
            "label": args.label, "profile": args.profile, "rate_requests_per_second": rate,
            "duration": args.duration, "wall_time_seconds": elapsed, "exit_code": process.returncode,
            "measured_at": datetime.now(timezone.utc).isoformat(), "code_commit": code_commit,
            "requests": metric(summary, "load_requests", "count", 0),
            "actual_requests_per_second": metric(summary, "load_requests", "rate", 0),
            "p50_ms": metric(summary, "load_http_duration", "med"),
            "p95_ms": metric(summary, "load_http_duration", "p(95)"),
            "max_ms": metric(summary, "load_http_duration", "max"),
            "unexpected_error_rate": metric(summary, "unexpected_errors", "rate", 1),
            "dropped_iterations": metric(summary, "dropped_iterations", "count", 0),
            "resources": monitor.summary(),
        }
        run["passed"] = process.returncode == 0 and run["unexpected_error_rate"] < 0.01 and run["p95_ms"] < 500 and run["dropped_iterations"] == 0
        result_path = evidence / f"load_{args.label}_{args.profile}_{rate}.json"
        result_path.write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
        runs.append({k:v for k,v in run.items() if k != "resources"})
        print(json.dumps(runs[-1], ensure_ascii=False))
        if not run["passed"] and args.stop_on_fail:
            break
        if rate != args.rates[-1]:
            time.sleep(args.cooldown)
    suite_path = evidence / f"load_suite_{args.label}_{args.profile}.json"
    if suite_path.exists():
        previous = json.loads(suite_path.read_text(encoding="utf-8")).get("runs", [])
        by_rate = {r["rate_requests_per_second"]: r for r in previous}
        by_rate.update({r["rate_requests_per_second"]: r for r in runs})
        runs = [by_rate[key] for key in sorted(by_rate)]
    suite = {"label": args.label, "profile": args.profile, "code_commit": code_commit, "system": system, "runs": runs, "maximum_passing_rate": max((r["rate_requests_per_second"] for r in runs if r["passed"]), default=0)}
    suite_path.write_text(json.dumps(suite, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"maximum_passing_rate={suite['maximum_passing_rate']}; {suite_path}")


if __name__ == "__main__":
    main()
