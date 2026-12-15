from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str
    database_schema: str
    session_secret: str
    session_cookie: str
    summary_strategy: str
    notification_mode: str
    rabbitmq_url: str
    queue_name: str
    smtp_host: str
    smtp_port: int
    mail_from: str
    evidence_dir: Path
    optimized_indexes: bool
    echo_sql: bool


def get_settings() -> Settings:
    strategy = os.getenv("SUMMARY_STRATEGY", "grouped").strip().lower()
    if strategy not in {"naive", "grouped"}:
        raise ValueError("SUMMARY_STRATEGY must be 'naive' or 'grouped'")
    notification_mode = os.getenv("NOTIFICATION_MODE", "sync").strip().lower()
    if notification_mode not in {"sync", "queue"}:
        raise ValueError("NOTIFICATION_MODE must be 'sync' or 'queue'")
    database_schema = os.getenv("DATABASE_SCHEMA", "egor_davydov").strip()
    if re.fullmatch(r"[a-z_][a-z0-9_]*", database_schema) is None:
        raise ValueError("DATABASE_SCHEMA must be a lowercase PostgreSQL identifier")
    return Settings(
        database_url=os.getenv(
            "DATABASE_URL",
            "postgresql+psycopg://egor_davydov@127.0.0.1:55432/egor_davydov_support",
        ),
        database_schema=database_schema,
        session_secret=os.getenv("SESSION_SECRET", "egor_davydov_local_coursework_secret"),
        session_cookie=os.getenv("SESSION_COOKIE", "egor_davydov_session"),
        summary_strategy=strategy,
        notification_mode=notification_mode,
        rabbitmq_url=os.getenv(
            "RABBITMQ_URL",
            "amqp://egor_davydov:egor_davydov_mq@127.0.0.1:25672/egor_davydov",
        ),
        queue_name=os.getenv("QUEUE_NAME", "egor_davydov.notifications"),
        smtp_host=os.getenv("SMTP_HOST", "127.0.0.1"),
        smtp_port=int(os.getenv("SMTP_PORT", "25025")),
        mail_from=os.getenv("MAIL_FROM", "support@egor-davydov.local"),
        evidence_dir=Path(os.getenv("EVIDENCE_DIR", PROJECT_ROOT / "evidence")),
        optimized_indexes=_bool("ENABLE_OPTIMIZED_INDEXES"),
        echo_sql=_bool("ECHO_SQL"),
    )
