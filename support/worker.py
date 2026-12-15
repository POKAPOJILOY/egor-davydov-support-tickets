from __future__ import annotations

import logging
import uuid

import pika

from .config import get_settings
from .db import SessionLocal, initialize_database
from .notifications import deliver_event

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("egor_davydov.worker")
settings = get_settings()


def main() -> None:
    initialize_database()
    parameters = pika.URLParameters(settings.rabbitmq_url)
    connection = pika.BlockingConnection(parameters)
    channel = connection.channel()
    channel.queue_declare(queue=settings.queue_name, durable=True)
    channel.basic_qos(prefetch_count=1)

    def on_message(ch, method, properties, body: bytes) -> None:
        try:
            event_id = uuid.UUID(body.decode("ascii"))
            with SessionLocal() as db:
                delivered = deliver_event(db, event_id)
            logger.info("event=%s delivered=%s", event_id, delivered)
            ch.basic_ack(delivery_tag=method.delivery_tag)
        except Exception:
            logger.exception("Failed to process message delivery_tag=%s", method.delivery_tag)
            ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)

    channel.basic_consume(queue=settings.queue_name, on_message_callback=on_message, consumer_tag="egor_davydov-worker")
    logger.info("Worker consumes %s", settings.queue_name)
    try:
        channel.start_consuming()
    except KeyboardInterrupt:
        channel.stop_consuming()
    finally:
        connection.close()


if __name__ == "__main__":
    main()
