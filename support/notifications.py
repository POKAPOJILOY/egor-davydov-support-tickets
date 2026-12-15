from __future__ import annotations

import smtplib
import uuid
from datetime import datetime, timezone
from email.message import EmailMessage

import pika
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from .config import get_settings
from .models import NotificationEvent, NotificationReceipt

settings = get_settings()


def send_email(recipient: str, subject: str, body: str) -> tuple[str, datetime]:
    message = EmailMessage()
    message["From"] = settings.mail_from
    message["To"] = recipient
    message["Subject"] = subject
    message_id = f"<{uuid.uuid4()}@egor-davydov.local>"
    message["Message-ID"] = message_id
    message.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        smtp.send_message(message)
    return message_id, datetime.now(timezone.utc)


def publish_event(event_id: uuid.UUID) -> None:
    parameters = pika.URLParameters(settings.rabbitmq_url)
    with pika.BlockingConnection(parameters) as connection:
        channel = connection.channel()
        channel.queue_declare(queue=settings.queue_name, durable=True)
        channel.basic_publish(
            exchange="",
            routing_key=settings.queue_name,
            body=str(event_id).encode("ascii"),
            properties=pika.BasicProperties(
                delivery_mode=pika.DeliveryMode.Persistent,
                content_type="text/plain",
                message_id=str(event_id),
                app_id="egor_davydov_support",
            ),
        )


def deliver_event(db: Session, event_id: uuid.UUID) -> bool:
    event = db.scalar(
        select(NotificationEvent)
        .where(NotificationEvent.event_id == event_id)
        .options(joinedload(NotificationEvent.ticket), joinedload(NotificationEvent.recipient))
    )
    if event is None:
        raise ValueError(f"Unknown notification event: {event_id}")
    event.delivery_count += 1
    receipt_exists = db.scalar(select(NotificationReceipt.id).where(NotificationReceipt.event_id == event_id))
    if receipt_exists is not None or event.processed_at is not None:
        db.commit()
        return False
    try:
        message_id, sent_at = send_email(
            event.recipient.email,
            f"[egor_davydov] Заявка №{event.ticket_id} закрыта",
            (
                f"Здравствуйте, {event.recipient.full_name}!\n\n"
                f"Заявка «{event.ticket.title}» переведена в статус «закрыта».\n"
                f"Событие: {event.event_id}.\n\n"
                "Служба поддержки egor_davydov"
            ),
        )
        db.add(NotificationReceipt(event_id=event_id, recipient=event.recipient.email, message_id=message_id, sent_at=sent_at))
        event.processed_at = sent_at
        event.last_error = None
        db.commit()
        return True
    except Exception as exc:
        db.rollback()
        failed_event = db.scalar(select(NotificationEvent).where(NotificationEvent.event_id == event_id))
        if failed_event is not None:
            failed_event.delivery_count += 1
            failed_event.last_error = str(exc)[:2000]
            db.commit()
        raise


def create_worker_connection() -> pika.BlockingConnection:
    return pika.BlockingConnection(pika.URLParameters(settings.rabbitmq_url))
