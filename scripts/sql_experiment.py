from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import event, text

from support.db import SessionLocal, engine
from support.service import summary_grouped, summary_naive

GROUPED_SQL = """
SELECT c.id, c.name, c.response_minutes,
       COUNT(t.id) AS open_count,
       COUNT(t.id) FILTER (
         WHERE COALESCE(t.first_response_at, now()) >
               t.created_at + c.response_minutes * INTERVAL '1 minute'
       ) AS violated_count
FROM categories AS c
LEFT JOIN tickets AS t
  ON t.category_id = c.id AND t.status IN ('new', 'in_work')
GROUP BY c.id, c.name, c.response_minutes
ORDER BY c.id
"""
INDEX_SQL = [
    """CREATE INDEX IF NOT EXISTS ix_tickets_created_id
       ON tickets (created_at DESC, id DESC)""",
    """CREATE INDEX IF NOT EXISTS ix_tickets_status_created
       ON tickets (status, created_at DESC, id DESC)""",
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["before", "grouped", "after"], required=True)
    parser.add_argument("--repetitions", type=int, default=20)
    args = parser.parse_args()
    query_count = 0
    def count_queries(*_):
        nonlocal query_count
        query_count += 1
    event.listen(engine, "before_cursor_execute", count_queries)
    try:
        if args.stage == "before":
            with engine.begin() as connection:
                connection.execute(text("DROP INDEX IF EXISTS ix_tickets_open_summary"))
                connection.execute(text("DROP INDEX IF EXISTS ix_tickets_created_id"))
                connection.execute(text("DROP INDEX IF EXISTS ix_tickets_status_created"))
        if args.stage == "after":
            with engine.begin() as connection:
                connection.execute(text("DROP INDEX IF EXISTS ix_tickets_open_summary"))
                for statement in INDEX_SQL:
                    connection.execute(text(statement))
                connection.execute(text("ANALYZE tickets"))
        strategy = summary_naive if args.stage == "before" else summary_grouped
        samples = []
        counts = []
        with SessionLocal() as db:
            for _ in range(3):
                strategy(db)
                db.rollback()
            for _ in range(args.repetitions):
                query_count = 0
                started = time.perf_counter_ns()
                rows = strategy(db)
                elapsed = (time.perf_counter_ns() - started) / 1_000_000
                samples.append(elapsed)
                counts.append(query_count)
                db.rollback()
            explain_sql = "EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) " + GROUPED_SQL
            plan = [row[0] for row in db.execute(text(explain_sql))]
            indexes = [row[0] for row in db.execute(text("SELECT indexname FROM pg_indexes WHERE tablename = 'tickets' ORDER BY indexname"))]
        ordered = sorted(samples)
        p95_index = max(0, min(len(ordered) - 1, round(0.95 * (len(ordered) - 1))))
        result = {
            "stage": args.stage,
            "measured_at": datetime.now(timezone.utc).isoformat(),
            "strategy": "naive" if args.stage == "before" else "grouped",
            "warmup": 3,
            "repetitions": args.repetitions,
            "samples_ms": samples,
            "query_counts": counts,
            "p50_ms": statistics.median(samples),
            "p95_ms": ordered[p95_index],
            "max_ms": max(samples),
            "mean_ms": statistics.mean(samples),
            "result_rows": len(rows),
            "ticket_indexes": indexes,
            "grouped_explain_analyze_buffers": plan,
        }
        evidence = Path(os.getenv("EVIDENCE_DIR", "evidence"))
        evidence.mkdir(parents=True, exist_ok=True)
        (evidence / f"sql_{args.stage}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        (evidence / f"sql_plan_{args.stage}.txt").write_text("\n".join(plan), encoding="utf-8")
        print(json.dumps({k:v for k,v in result.items() if k not in {'samples_ms','grouped_explain_analyze_buffers'}}, ensure_ascii=False, indent=2))
        print("\n".join(plan[-5:]))
    finally:
        event.remove(engine, "before_cursor_execute", count_queries)


if __name__ == "__main__":
    main()
