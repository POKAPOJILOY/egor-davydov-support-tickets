from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

os.environ.setdefault("SESSION_SECRET", "egor_davydov_test_secret")
os.environ.setdefault("SUMMARY_STRATEGY", "grouped")
os.environ.setdefault("NOTIFICATION_MODE", "sync")

from support.db import SessionLocal, engine, ensure_schema
from support.main import app
from support.models import Base, Category, Ticket, User
from support.security import hash_password


@pytest.fixture()
def client():
    ensure_schema()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        demo = User(id=1, username="demo", email="demo@egor-davydov.local", full_name="Егор Давыдов", role="support", password_hash=hash_password("demo12345"))
        user = User(id=2, username="user", email="user@egor-davydov.local", full_name="Анна Иванова", role="user", password_hash=hash_password("user12345"))
        other = User(id=3, username="other", email="other@egor-davydov.local", full_name="Пётр Смирнов", role="user", password_hash=hash_password("password12345"))
        cat1 = Category(id=1, name="Доступ", response_minutes=30)
        cat2 = Category(id=2, name="Оборудование", response_minutes=60)
        db.add_all([demo, user, other, cat1, cat2])
        db.flush()
        db.add_all([
            Ticket(id=1, title="Не работает VPN", description="После обновления не устанавливается соединение.", status="new", category_id=1, author_id=2, created_at=now - timedelta(minutes=10), updated_at=now - timedelta(minutes=10)),
            Ticket(id=2, title="Чужая заявка", description="Обращение другого пользователя для проверки прав.", status="in_work", category_id=2, author_id=3, assignee_id=1, created_at=now - timedelta(hours=2), updated_at=now - timedelta(hours=1), first_response_at=now - timedelta(hours=2, minutes=-70)),
        ])
        db.commit()
        for table in ("users", "categories", "tickets"):
            db.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), (SELECT max(id) FROM {table}))"))
        db.commit()
    with TestClient(app) as test_client:
        yield test_client
    Base.metadata.drop_all(engine)


@pytest.fixture()
def support_client(client):
    response = client.post("/api/auth/login", json={"username": "demo", "password": "demo12345"})
    assert response.status_code == 200
    return client


@pytest.fixture()
def user_client(client):
    response = client.post("/api/auth/login", json={"username": "user", "password": "user12345"})
    assert response.status_code == 200
    return client


@pytest.fixture()
def no_email(monkeypatch):
    sent = []
    def fake_send(recipient, subject, body):
        sent.append({"recipient": recipient, "subject": subject, "body": body})
        return f"<test-{len(sent)}@egor-davydov.local>", datetime.now(timezone.utc)
    monkeypatch.setattr("support.notifications.send_email", fake_send)
    return sent
