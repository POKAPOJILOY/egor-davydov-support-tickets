from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from .config import get_settings
from .models import NotificationEvent, Ticket, User
from .notifications import deliver_event, publish_event

settings = get_settings()
ALLOWED_TRANSITIONS = {
    "new": {"new", "in_work", "closed"},
    "in_work": {"in_work", "closed", "new"},
    "closed": {"closed", "in_work"},
}


def change_status(db: Session, ticket: Ticket, new_status: str, actor: User) -> tuple[Ticket, uuid.UUID | None]:
    if actor.role != "support":
        raise HTTPException(status_code=403, detail="Только сотрудник поддержки может менять статус")
    if new_status not in ALLOWED_TRANSITIONS[ticket.status]:
        raise HTTPException(status_code=409, detail=f"Переход {ticket.status} → {new_status} запрещён")
    changed = ticket.status != new_status
    ticket.status = new_status
    ticket.assignee_id = ticket.assignee_id or actor.id
    event_id = None
    if changed and new_status == "closed":
        event_id = uuid.uuid4()
        db.add(NotificationEvent(event_id=event_id, ticket_id=ticket.id, recipient_id=ticket.author_id, status=new_status))
    db.commit()

    if event_id is not None:
        if settings.notification_mode == "queue":
            try:
                publish_event(event_id)
            except Exception as exc:
                event = db.query(NotificationEvent).filter(NotificationEvent.event_id == event_id).one()
                event.last_error = str(exc)[:2000]
                db.commit()
                raise HTTPException(status_code=503, detail="Заявка закрыта, но событие не отправлено в очередь") from exc
            event = db.query(NotificationEvent).filter(NotificationEvent.event_id == event_id).one()
            event.published_at = datetime.now(timezone.utc)
            db.commit()
        else:
            try:
                deliver_event(db, event_id)
            except Exception as exc:
                raise HTTPException(status_code=502, detail="Заявка закрыта, но письмо не доставлено") from exc
    return ticket, event_id
