from __future__ import annotations

from support.db import SessionLocal
from support.models import NotificationEvent, Ticket
from support.service import summary_grouped, summary_naive


def test_health_is_public(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["database"] == "postgresql"


def test_login_and_me(client):
    login = client.post("/api/auth/login", json={"username": "demo", "password": "demo12345"})
    assert login.status_code == 200
    assert login.json()["role"] == "support"
    assert "HttpOnly" in login.headers["set-cookie"]
    assert client.get("/api/auth/me").json()["username"] == "demo"


def test_wrong_password_is_rejected(client):
    response = client.post("/api/auth/login", json={"username": "demo", "password": "wrong"})
    assert response.status_code == 401


def test_me_requires_authentication(client):
    assert client.get("/api/auth/me").status_code == 401


def test_categories_require_authentication(client):
    assert client.get("/api/categories").status_code == 401


def test_categories_are_available_after_login(user_client):
    response = user_client.get("/api/categories")
    assert response.status_code == 200
    assert response.json()[0]["response_minutes"] == 30


def test_create_ticket(user_client):
    response = user_client.post("/api/tickets", json={"title": "Не печатает принтер", "description": "Принтер включён, но документ остаётся в очереди.", "category_id": 2})
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "new"
    assert body["author_name"] == "Анна Иванова"


def test_create_ticket_rejects_unknown_category(user_client):
    response = user_client.post("/api/tickets", json={"title": "Новая проблема", "description": "Подробное описание проблемы", "category_id": 999})
    assert response.status_code == 422


def test_user_sees_only_own_tickets(user_client):
    body = user_client.get("/api/tickets").json()
    assert body["total"] == 1
    assert {item["id"] for item in body["items"]} == {1}


def test_support_sees_all_tickets(support_client):
    assert support_client.get("/api/tickets").json()["total"] == 2


def test_status_filter(support_client):
    body = support_client.get("/api/tickets", params={"status": "new"}).json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == 1


def test_invalid_status_filter(support_client):
    assert support_client.get("/api/tickets", params={"status": "unknown"}).status_code == 422


def test_category_filter(support_client):
    body = support_client.get("/api/tickets", params={"category_id": 2}).json()
    assert [item["id"] for item in body["items"]] == [2]


def test_search_filter(support_client):
    body = support_client.get("/api/tickets", params={"q": "VPN"}).json()
    assert body["total"] == 1
    assert body["items"][0]["title"] == "Не работает VPN"


def test_pagination_reports_pages(support_client):
    body = support_client.get("/api/tickets", params={"page_size": 1, "page": 2}).json()
    assert body["pages"] == 2
    assert body["page"] == 2
    assert len(body["items"]) == 1


def test_owner_can_open_ticket(user_client):
    assert user_client.get("/api/tickets/1").status_code == 200


def test_user_cannot_open_someone_elses_ticket(user_client):
    assert user_client.get("/api/tickets/2").status_code == 403


def test_support_can_open_someone_elses_ticket(support_client):
    assert support_client.get("/api/tickets/2").status_code == 200


def test_missing_ticket_returns_404(support_client):
    assert support_client.get("/api/tickets/999").status_code == 404


def test_author_can_comment(user_client):
    response = user_client.post("/api/tickets/1/comments", json={"body": "Проблема всё ещё повторяется"})
    assert response.status_code == 201
    assert response.json()["author_role"] == "user"


def test_blank_comment_is_rejected(user_client):
    assert user_client.post("/api/tickets/1/comments", json={"body": "  "}).status_code == 422


def test_author_comment_does_not_set_first_response(user_client):
    user_client.post("/api/tickets/1/comments", json={"body": "Дополнительные сведения"})
    assert user_client.get("/api/tickets/1").json()["first_response_at"] is None


def test_support_comment_sets_first_response(support_client):
    response = support_client.post("/api/tickets/1/comments", json={"body": "Проверяем настройки сервера"})
    assert response.status_code == 201
    ticket = support_client.get("/api/tickets/1").json()
    assert ticket["first_response_at"] is not None
    assert ticket["assignee_id"] == 1


def test_user_cannot_change_status(user_client):
    assert user_client.patch("/api/tickets/1/status", json={"status": "closed"}).status_code == 403


def test_support_can_change_status(support_client, no_email):
    response = support_client.patch("/api/tickets/1/status", json={"status": "in_work"})
    assert response.status_code == 200
    assert response.json()["status"] == "in_work"


def test_invalid_status_is_rejected(support_client):
    assert support_client.patch("/api/tickets/1/status", json={"status": "done"}).status_code == 422


def test_closed_ticket_cannot_be_commented(support_client, no_email):
    assert support_client.patch("/api/tickets/1/status", json={"status": "closed"}).status_code == 200
    response = support_client.post("/api/tickets/1/comments", json={"body": "Поздний комментарий"})
    assert response.status_code == 409


def test_closed_ticket_cannot_return_to_new(support_client, no_email):
    support_client.patch("/api/tickets/1/status", json={"status": "closed"})
    response = support_client.patch("/api/tickets/1/status", json={"status": "new"})
    assert response.status_code == 409


def test_close_sends_one_notification(support_client, no_email):
    response = support_client.patch("/api/tickets/1/status", json={"status": "closed"})
    assert response.status_code == 200
    assert len(no_email) == 1
    assert "egor_davydov" in no_email[0]["subject"]
    with SessionLocal() as db:
        assert db.query(NotificationEvent).count() == 1


def test_repeated_close_does_not_duplicate_notification(support_client, no_email):
    support_client.patch("/api/tickets/1/status", json={"status": "closed"})
    response = support_client.patch("/api/tickets/1/status", json={"status": "closed"})
    assert response.status_code == 200
    assert len(no_email) == 1


def test_summary_requires_support_role(user_client):
    assert user_client.get("/api/summary").status_code == 403


def test_summary_counts_open_and_violated(support_client):
    rows = support_client.get("/api/summary").json()
    access = next(row for row in rows if row["id"] == 1)
    equipment = next(row for row in rows if row["id"] == 2)
    assert access["open_count"] == 1
    assert access["violated_count"] == 0
    assert equipment["open_count"] == 1
    assert equipment["violated_count"] == 1


def test_naive_and_grouped_summary_match(support_client):
    with SessionLocal() as db:
        assert summary_naive(db) == summary_grouped(db)


def test_logout_removes_session(user_client):
    assert user_client.post("/api/auth/logout").status_code == 204
    assert user_client.get("/api/auth/me").status_code == 401


def test_security_headers(client):
    response = client.get("/login")
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["x-content-type-options"] == "nosniff"
