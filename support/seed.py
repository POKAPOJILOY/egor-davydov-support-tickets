from __future__ import annotations

import argparse
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select, text

from .config import get_settings
from .db import SessionLocal, engine, ensure_schema, initialize_database
from .models import Base, Category, Comment, Ticket, User
from .security import hash_password

PREFIX = "egor_davydov"
RANDOM_SEED = 24022026
BASE_TIME = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
SIZES = {
    "small": {"users": 50, "categories": 5, "tickets": 300, "comments": 900},
    "work": {"users": 3000, "categories": 10, "tickets": 60000, "comments": 180000},
}
CATEGORY_DATA = [
    ("Доступ и учётные записи", 15),
    ("Рабочее место", 30),
    ("Программное обеспечение", 45),
    ("Сеть и подключение", 30),
    ("Почта и календарь", 60),
    ("Периферия", 90),
    ("Информационная безопасность", 20),
    ("Закупка и замена", 240),
    ("Корпоративные системы", 120),
    ("Прочие обращения", 180),
]
SUBJECTS = ["Не открывается", "Не удаётся настроить", "Периодически пропадает", "Нужно восстановить", "Ошибка при запуске", "Медленно работает"]
OBJECTS = ["корпоративная почта", "VPN на ноутбуке", "доступ к общей папке", "принтер в кабинете", "учётная запись", "клиент 1С", "видеосвязь", "сетевой диск", "подпись документа", "рабочий телефон"]
DETAILS = [
    "Проблема повторилась после перезапуска. Доступ нужен для текущей работы отдела.",
    "Проверил кабель и перезапустил приложение, результат не изменился. Сообщение об ошибке сохранил.",
    "Обращение заведено по просьбе руководителя. Прошу указать, какие сведения нужны дополнительно.",
    "До сегодняшнего дня всё работало штатно. Изменений в настройках самостоятельно не выполнял.",
]
COMMENT_TEXTS = [
    "Проверяю настройки и журнал событий. Сообщу результат в этой заявке.",
    "Добавляю скриншот сообщения об ошибке и время последней попытки.",
    "Доступ восстановлен, прошу проверить со своей стороны.",
    "Потребуется согласование с системным администратором. Заявку взял в работу.",
    "Повторил действия по инструкции, теперь всё работает. Спасибо.",
    "Назначено обслуживание рабочего места на ближайшее время.",
]


def copy_rows(connection, table: str, columns: list[str], rows) -> None:
    quoted_columns = ", ".join(columns)
    with connection.cursor() as cursor:
        with cursor.copy(f"COPY {table} ({quoted_columns}) FROM STDIN") as copy:
            for row in rows:
                copy.write_row(row)


def seed(dataset: str, reset: bool) -> dict:
    if dataset not in SIZES:
        raise ValueError(f"Unknown dataset {dataset}")
    ensure_schema()
    if reset:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    initialize_database()
    with SessionLocal() as db:
        if (db.scalar(select(func.count(User.id))) or 0) > 0:
            raise RuntimeError("Database is not empty. Use --reset only for the dedicated coursework database.")

    size = SIZES[dataset]
    rng = random.Random(RANDOM_SEED)
    demo_hash = hash_password("demo12345")
    user_hash = hash_password("user12345")
    standard_hash = hash_password("password12345")
    connection = engine.raw_connection()
    try:
        def users():
            yield (1, "demo", "demo@egor-davydov.local", "Давыдов Егор Михайлович", demo_hash, "support", BASE_TIME)
            yield (2, "user", "user@egor-davydov.local", "Иванова Анна Сергеевна", user_hash, "user", BASE_TIME)
            for i in range(3, size["users"] + 1):
                role = "support" if i % 500 == 0 else "user"
                yield (i, f"egor_davydov_user_{i}", f"user{i}@egor-davydov.local", f"Пользователь {i}", standard_hash, role, BASE_TIME)

        copy_rows(connection, "users", ["id", "username", "email", "full_name", "password_hash", "role", "created_at"], users())
        copy_rows(
            connection,
            "categories",
            ["id", "name", "response_minutes"],
            ((i, CATEGORY_DATA[i - 1][0], CATEGORY_DATA[i - 1][1]) for i in range(1, size["categories"] + 1)),
        )

        ticket_rows = []
        for i in range(1, size["tickets"] + 1):
            category_id = 1 + (i - 1) % size["categories"]
            norm = CATEGORY_DATA[category_id - 1][1]
            author_id = 2 if i == 1 else 3 + rng.randrange(size["users"] - 2)
            created = BASE_TIME - timedelta(minutes=rng.randrange(0, 90 * 24 * 60))
            roll = rng.random()
            status = "closed" if roll < 0.55 else ("in_work" if roll < 0.80 else "new")
            response_probability = {"new": 0.10, "in_work": 0.70, "closed": 0.95}[status]
            has_response = rng.random() < response_probability
            response_delay = max(1, int(norm * rng.uniform(0.25, 1.8)))
            first_response = created + timedelta(minutes=response_delay) if has_response else None
            assignee = 1 if status != "new" or has_response else None
            title = f"{rng.choice(SUBJECTS)} {rng.choice(OBJECTS)}"
            description = f"{title}. {rng.choice(DETAILS)} Номер обращения в исходном наборе: {PREFIX}-{i:06d}."
            ticket_rows.append((i, title, description, status, category_id, author_id, assignee, created, created, first_response))

        copy_rows(
            connection,
            "tickets",
            ["id", "title", "description", "status", "category_id", "author_id", "assignee_id", "created_at", "updated_at", "first_response_at"],
            ticket_rows,
        )

        def comments():
            comment_id = 1
            for ticket in ticket_rows:
                ticket_id, _, _, _, _, author_id, _, created, _, first_response = ticket
                for position in range(size["comments"] // size["tickets"]):
                    is_support = position == 0 and first_response is not None
                    comment_author = 1 if is_support else author_id
                    comment_time = first_response if position == 0 and first_response else created + timedelta(minutes=(position + 1) * 17)
                    yield (comment_id, ticket_id, comment_author, COMMENT_TEXTS[(ticket_id + position) % len(COMMENT_TEXTS)], comment_time)
                    comment_id += 1

        copy_rows(connection, "comments", ["id", "ticket_id", "author_id", "body", "created_at"], comments())
        with connection.cursor() as cursor:
            for table in ("users", "categories", "tickets", "comments"):
                cursor.execute(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), (SELECT max(id) FROM {table}))")
            cursor.execute("ANALYZE users; ANALYZE categories; ANALYZE tickets; ANALYZE comments;")
        connection.commit()
    finally:
        connection.close()

    with SessionLocal() as db:
        actual = {
            "users": db.scalar(select(func.count(User.id))),
            "categories": db.scalar(select(func.count(Category.id))),
            "tickets": db.scalar(select(func.count(Ticket.id))),
            "comments": db.scalar(select(func.count(Comment.id))),
        }
        database_version = db.scalar(text("SHOW server_version"))
    result = {
        "prefix": PREFIX,
        "database_schema": get_settings().database_schema,
        "dataset": dataset,
        "random_seed": RANDOM_SEED,
        "base_time": BASE_TIME.isoformat(),
        "expected": size,
        "actual": actual,
        "postgresql_version": database_version,
        "accounts": {"support": "demo / demo12345", "user": "user / user12345"},
    }
    evidence = get_settings().evidence_dir
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / f"seed_{dataset}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Заполнение базы egor_davydov воспроизводимыми данными")
    parser.add_argument("--dataset", choices=SIZES, default="small")
    parser.add_argument("--reset", action="store_true", help="Удалить данные только в выделенной учебной базе")
    args = parser.parse_args()
    print(json.dumps(seed(args.dataset, args.reset), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
