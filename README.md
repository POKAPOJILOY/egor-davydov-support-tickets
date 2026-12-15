# Заявки в службу поддержки

Курсовой проект Давыдова Егора Михайловича, группа БИСТ-24-ПО-2. Дисциплина — «Оптимизация клиент-серверных приложений». Персональный префикс: `egor_davydov`.

Репозиторий: <https://github.com/POKAPOJILOY/egor-davydov-support-tickets>.

Пояснительная записка: [DOCX](<docs/Курсовая работа. Заявки в службу поддержки. Давыдов Егор Михайлович.docx>). Сценарий нагрузочного испытания: [load/k6.js](load/k6.js). Подтверждения измерений и испытаний: [evidence/](evidence/).

## 1. Назначение и возможности

Сервис предназначен для учёта обращений в службу поддержки:

- роль `user` видит и комментирует только собственные заявки;
- роль `support` видит все заявки, отвечает, меняет статусы и открывает сводку;
- реализованы поиск, фильтры, сортировка и пагинация списка, карточка с перепиской и создание заявки;
- для категории задаётся норматив первого ответа; сводка считает открытые заявки и нарушения срока;
- первый комментарий сотрудника фиксирует `first_response_at`; закрытую заявку нельзя комментировать; повторное закрытие не создаёт второе событие;
- сводка имеет исходный алгоритм `naive` и оптимизированный `grouped`;
- уведомления отправляются синхронно через SMTP либо через RabbitMQ и отдельный worker;
- `notification_events` и уникальный `notification_receipts.event_id` обеспечивают постоянную идемпотентность: повторный `event_id` не создаёт второе письмо.

## 2. Требования

| Компонент | Проверенная версия |
|---|---|
| Python | 3.12.12 |
| FastAPI / uvicorn | 0.116.1 / 0.35.0 |
| SQLAlchemy / psycopg | 2.0.59 / 3.3.10 |
| PostgreSQL | 15.20 |
| RabbitMQ | 3.10.8 |
| k6 | 0.54.0 |
| py-spy | 0.4.4 |
| SMTP-приёмник для проверки | aiosmtpd 1.4.6 |

Для запуска через Compose нужны Docker и Docker Compose. Для локального запуска — Python 3.12, PostgreSQL 15 и, только в режиме очереди, RabbitMQ.

Получение проекта:

```bash
git clone https://github.com/POKAPOJILOY/egor-davydov-support-tickets.git
cd egor-davydov-support-tickets
```

## 3. Установка и запуск

### Docker Compose

```bash
docker compose up --build -d
docker compose run --rm app python -m support.seed --dataset work --reset
```

Открыть `http://localhost:8000`. После наполнения доступны учётные записи:

- сотрудник: `demo` / `demo12345`;
- пользователь: `user` / `user12345`.

Swagger: `http://localhost:8000/docs`. RabbitMQ Management: `http://localhost:15672` (`egor_davydov` / `egor_davydov_mq`).

Для малого набора:

```bash
docker compose run --rm app python -m support.seed --dataset small --reset
```

Остановка без удаления данных:

```bash
docker compose down
```

`--reset` удаляет данные в указанной базе. Его можно применять только к выделенной учебной базе. Пароли и секреты из Compose и примеров предназначены исключительно для локального стенда.

### Локальный запуск

Создайте отдельные базы `egor_davydov_support` и `egor_davydov_test`, затем выполните из корня проекта:

```bash
python -m pip install -r requirements.txt
cp .env.example .env
# Загрузите значения .env в среду способом вашей ОС.
python -m support.seed --dataset small --reset
python -m uvicorn support.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Приложение использует схему PostgreSQL `egor_davydov`, а не `public`. Схема создаётся автоматически; имя проверяется как безопасный PostgreSQL-идентификатор.

Во втором терминале для `NOTIFICATION_MODE=queue`:

```bash
python -m support.worker
```

Локальный SMTP-приёмник для доказательств:

```bash
python scripts/smtp_sink.py
```

Он слушает `127.0.0.1:25025` и сохраняет фактические `.eml` и JSON в `evidence/mailbox/`.

## 4. Переменные окружения

Пример без производственных секретов находится в `.env.example`.

| Переменная | Пример / значение по умолчанию | Назначение |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://egor_davydov:changeme@127.0.0.1:5432/egor_davydov_support` | Подключение SQLAlchemy к PostgreSQL. |
| `DATABASE_SCHEMA` | `egor_davydov` | Отдельная схема проекта; строчный безопасный идентификатор. |
| `SESSION_SECRET` | `replace_with_a_long_random_value` | Подпись сессионной cookie; заменить на случайное значение. |
| `SESSION_COOKIE` | `egor_davydov_session` | Имя сессионной cookie. |
| `SUMMARY_STRATEGY` | `grouped` или `naive` | Алгоритм сводки. |
| `ENABLE_OPTIMIZED_INDEXES` | `1` или `0` | Создание двух дополнительных индексов при запуске. |
| `NOTIFICATION_MODE` | `sync` или `queue` | Синхронный SMTP либо RabbitMQ. |
| `RABBITMQ_URL` | `amqp://egor_davydov:egor_davydov_mq@127.0.0.1:5672/egor_davydov` | Подключение к локальному брокеру. |
| `QUEUE_NAME` | `egor_davydov.notifications` | Имя durable-очереди. |
| `SMTP_HOST`, `SMTP_PORT` | `127.0.0.1`, `25025` | Параметры SMTP. |
| `MAIL_FROM` | `support@egor-davydov.local` | Адрес отправителя. |
| `EVIDENCE_DIR` | `./evidence` | Каталог писем и результатов проверок. |
| `ECHO_SQL` | `0` | SQL-лог SQLAlchemy; для итоговых замеров выключен. |
| `TEST_DATABASE_URL` | `postgresql+psycopg://egor_davydov@127.0.0.1:55432/egor_davydov_test` | Отдельная база автоматических тестов. |

Для операционного access-log uvicorn используйте надёжный локальный диск. В ходе работы запись журнала на FUSE-хранилище вызывала `OSError: [Errno 5] Input/output error` и искажала задержки; итоговые серии выполнены с журналом на локальном `/tmp`.

## 5. Проверка работоспособности

После запуска:

```bash
curl -i http://127.0.0.1:8000/api/health
curl -i -c /tmp/egor_cookies.txt \
  -H 'Content-Type: application/json' \
  -d '{"username":"demo","password":"demo12345"}' \
  http://127.0.0.1:8000/api/auth/login
curl -i -b /tmp/egor_cookies.txt http://127.0.0.1:8000/api/summary
```

Ожидается `200` от health и login, затем `200` и массив из десяти строк сводки на рабочем наборе. Health возвращает активные `summary_strategy` и `notification_mode`.

Автоматические тесты используют отдельную базу. Перед каждым тестом в ней пересоздаются таблицы схемы `egor_davydov`; отдельная схема на каждый тест не создаётся.

```bash
TEST_DATABASE_URL='postgresql+psycopg://egor_davydov@127.0.0.1:55432/egor_davydov_test' python -m pytest -q
```

Итоговый подтверждённый прогон: **35 passed in 35.21s**; полный вывод — `evidence/pytest.txt`.

## 6. Контракт REST API

Все запросы, кроме login, logout и health, требуют сессионную cookie. Ответы и ошибки используют JSON; `204` возвращается без тела.

| Метод и путь | Параметры | Успешный ответ | Основные ошибки |
|---|---|---|---|
| `POST /api/auth/login` | JSON: `username` 1–80, `password` 1–200 | `200 UserOut`; устанавливает `HttpOnly`-cookie | `401` неверные учётные данные; `422` схема |
| `POST /api/auth/logout` | Нет | `204`, удаляет cookie | Обычно нет |
| `GET /api/auth/me` | Сессия | `200 UserOut`: `id`, `username`, `email`, `full_name`, `role` | `401` |
| `GET /api/categories` | Сессия | `200 CategoryOut[]`: `id`, `name`, `response_minutes` | `401` |
| `GET /api/tickets` | Query: `page` ≥ 1, `page_size` 1–100, `status=new/in_work/closed`, `category_id` > 0, `q` ≤ 200 | `200 TicketListOut`: `items`, `total`, `page`, `page_size`, `pages` | `401`, `422` |
| `POST /api/tickets` | JSON: `title` 3–200, `description` 10–10000, `category_id` > 0 | `201 TicketDetail` | `401`, `422`, в том числе несуществующая категория |
| `GET /api/tickets/{ticket_id}` | Целочисленный `ticket_id`; сессия | `200 TicketDetail` с комментариями | `401`, `403` чужая заявка, `404`, `422` |
| `POST /api/tickets/{ticket_id}/comments` | `ticket_id`; JSON: `body` 2–5000 | `201 CommentOut` | `401`, `403`, `404`, `409` закрыта, `422` |
| `PATCH /api/tickets/{ticket_id}/status` | `ticket_id`; JSON: `status=new/in_work/closed`; только support | `200 TicketDetail` | `401`, `403`, `404`, `409` запрещённый переход, `422`; `503` при ошибке публикации queue |
| `GET /api/summary` | Только support | `200 SummaryItem[]`: категория, норматив, `open_count`, `violated_count` | `401`, `403` |
| `GET /api/health` | Нет | `200 HealthOut`: состояние, СУБД, режимы, соединения | `500` при недоступной БД |

Полные JSON-схемы доступны в Swagger `/docs` после запуска.

## Воспроизведение измерений

Все команды выполняются из корня репозитория. Для HTTP-замеров приложение должно работать на `127.0.0.1:8000`. В JSON сохраняются сырые `samples_ms`, коды ответов, версия коммита и сведения о стенде.

### Наполнение и одиночные замеры

```bash
python -m support.seed --dataset small --reset
python scripts/measure_contract.py --label repro_small_naive --repetitions 20
```

Для рабочего набора до оптимизации остановите приложение, задайте `SUMMARY_STRATEGY=naive`, `ENABLE_OPTIMIZED_INDEXES=0` и `NOTIFICATION_MODE=sync`, затем:

```bash
python -m support.seed --dataset work --reset
python scripts/sql_experiment.py --stage before --repetitions 20
python scripts/measure_contract.py --label repro_work_naive --repetitions 20
python scripts/db_breakdown.py --label repro_work_naive --strategy naive --repetitions 20
```

Для итогового состояния восстановите рабочее наполнение, задайте `SUMMARY_STRATEGY=grouped`, `ENABLE_OPTIMIZED_INDEXES=1`, перезапустите приложение и выполните:

```bash
python scripts/sql_experiment.py --stage grouped --repetitions 20
python scripts/sql_experiment.py --stage after --repetitions 20
python scripts/measure_contract.py --label repro_work_optimized --repetitions 20
python scripts/db_breakdown.py --label repro_work_optimized --strategy grouped --repetitions 20
```

Три стадии `before`, `grouped`, `after` для непосредственного сравнения SQL нужно выполнять подряд на одном свежем наполнении. `measure_contract.py` добавляет по 23 заявки и комментария (3 прогрева и 20 измерений), поэтому после него набор уже не побайтово равен исходному.

### Нагрузка k6

Перед **каждым сценарием** восстановите рабочее наполнение, чтобы записи предыдущего сценария не меняли условия. Приложение и его access-log должны работать стабильно; мониторинг требует PID приложения и основного процесса PostgreSQL.

```bash
export DATABASE_URL='postgresql+psycopg://egor_davydov@127.0.0.1:55432/egor_davydov_support'
python scripts/run_k6.py --label repro_baseline --profile mixed \
  --rates 1 2 --duration 30s --max-ticket-id 60000 \
  --app-pid APP_PID --postgres-pid POSTGRES_PID --stop-on-fail
python scripts/run_k6.py --label repro_optimized --profile mixed \
  --rates 1 2 4 8 16 32 64 128 --duration 30s --max-ticket-id 60000 \
  --app-pid APP_PID --postgres-pid POSTGRES_PID
python scripts/run_k6.py --label repro_optimized --profile heavy \
  --rates 1 2 4 8 16 32 64 128 --duration 30s --max-ticket-id 60000 \
  --app-pid APP_PID --postgres-pid POSTGRES_PID
```

Смешанный профиль: список 30 %, карточка 18 %, комментарий 12 %, создание 10 %, статус 8 %, сводка 7 %, категории 5 %, `/auth/me` 5 %, health 5 %. Heavy состоит только из сводки. Каждая ступень длится 30 секунд; login выполняется в `setup()` и не входит в `load_http_duration`.

Ступень пройдена только при одновременном выполнении: p95 < 500 мс, `unexpected_errors < 1 %`, `dropped_iterations = 0`, код k6 = 0. `run_k6.py` также сохраняет фактическую частоту и ресурсы. RSS PostgreSQL суммируется по процессам и является верхней оценкой из-за shared memory; редкие снимки `active=0` не доказывают отсутствие активности между ними.

### Профилирование

```bash
py-spy record --rate 50 --duration 45 --format flamegraph \
  --output evidence/profile_repro.svg -- \
  python -m uvicorn support.main:app --host 127.0.0.1 --port 8001 --workers 1
```

Во время записи запустите heavy-профиль на порт 8001. Итоговый исходный профиль `evidence/profile_final_baseline.svg`: 50 Гц, 45 секунд, 843 снимка, 0 ошибок.

### RabbitMQ и SMTP

Для синхронной серии задайте `NOTIFICATION_MODE=sync`:

```bash
python scripts/queue_experiment.py --stage sync --count 5
```

Для `NOTIFICATION_MODE=queue` остановите worker и выполните:

```bash
python scripts/queue_experiment.py --stage accumulate --count 5
```

Запустите worker:

```bash
python -m support.worker
```

В другом терминале:

```bash
python scripts/queue_experiment.py --stage drain
python scripts/queue_experiment.py --stage queue_live --count 5
python scripts/queue_experiment.py --stage duplicate
```

Проверяются фактические `.eml`, глубина очереди, `delivery_count`, единственная квитанция и неизменный `Message-ID`.

## Подтверждённые итоговые результаты

Стенд: 2 логических CPU, 3,8 GiB RAM, Python 3.12.12, PostgreSQL 15.20, один uvicorn worker, JIT PostgreSQL отключён. Основные серии относятся к коммиту `87095683e9f87b872a3bfe6e3ef3316769938ca9`; последующие правки документации не меняют алгоритмы. Время в JSON указано в UTC.

| Операция | До: p50 / p95 / max, мс | После: p50 / p95 / max, мс |
|---|---:|---:|
| Список заявок | 38,90 / 42,20 / 45,38 | 9,48 / 10,81 / 11,90 |
| Карточка | 19,28 / 21,89 / 24,97 | 16,20 / 21,60 / 22,05 |
| Сводка | 498,85 / 526,99 / 532,72 | 23,12 / 24,67 / 25,63 |
| Создание заявки | 20,20 / 22,30 / 22,89 | 17,17 / 20,28 / 24,70 |
| Комментарий | 20,23 / 22,63 / 26,70 | 22,16 / 27,54 / 27,98 |
| Смена статуса | 35,65 / 38,25 / 41,89 | 37,37 / 40,25 / 40,61 |

Комментарий и статус в этой серии не ускорились: оптимизация не была равномерной. Login остаётся около 234 мс из-за bcrypt и намеренно не включён в нагрузочный p95.

Прямой SQL-эксперимент на одном свежем наборе:

| Состояние | SQL-запросов | p50, мс | p95, мс | max, мс |
|---|---:|---:|---:|---:|
| До: naive, только PK | 21 | 465,89 | 493,78 | 513,23 |
| Grouped без новых индексов | 1 | 13,20 | 14,61 | 20,28 |
| Grouped + два составных индекса | 1 | 13,10 | 14,28 | 14,42 |

| Профиль | До оптимизации | После оптимизации |
|---|---|---|
| Смешанный | 1 зап./с пройден: p95 = 339,79 мс; 2 не пройден: p95 = 605,52 мс | 64 пройден: 1920 запросов, p95 = 65,59 мс, 0 ошибок и пропусков; 128 не пройден |
| Только сводка | Уже 1 не пройден: p95 = 540,88 мс | 64 пройден: 1919 запросов, p95 = 28,75 мс, 0 ошибок и пропусков; 128 не пройден |

На 128 mixed: p95 = 890,39 мс, 3327 пропусков; на 128 heavy: p95 = 752,20 мс, 3177 пропусков. Неожиданных HTTP-ответов в итоговых сериях не было. Отказы вызваны p95 и/или пропущенными итерациями.

Дополнительный опыт с двумя workers на mixed 128 не улучшил результат: p95 = 1720,64 мс, 2883 пропуска, фактическая частота 21,72 зап./с. Поэтому ограничение нельзя объяснять только одним процессом приложения. На heavy 64 PostgreSQL в среднем использовал 103,19 % одного ядра, что указывает на базу как вероятный ограничитель, но не доказывает единственную причину излома на 128.

Очередь в малой серии не дала выигрыша по медиане HTTP: 58,44 мс синхронно против 59,09 мс при работающем worker. Подтверждённый эффект — разделение сохранения статуса и SMTP-доставки: при остановленном worker накопились 5 сообщений, после запуска все 5 обработаны, очередь стала пустой. Повторный `event_id` изменил `delivery_count` с 1 до 2, но оставил одну квитанцию и прежний `Message-ID`.

## Структура репозитория

- `support/` — приложение, бизнес-правила, модели, шаблоны и worker;
- `tests/` — 35 модульных и контрактных тестов;
- `scripts/` — HTTP-замеры, разложение времени, SQL, k6, SMTP и очередь;
- `load/k6.js` — смешанный и heavy-профили;
- `migrations/` — схема и окончательные индексы;
- `docs/` — пояснительная записка;
- `evidence/` — сырые JSON, журналы, планы, профили и снимки интерфейса.

Для итогового отчёта используются `contract_final_*.json`, `db_breakdown_final_*.json`, `sql_before/grouped/after.json`, `load_suite_baseline_local_log_*.json`, `load_suite_final_local_log_*.json`, `load_suite_tuning_workers2_mixed.json`, `profile_final_baseline.svg`, `summary_equivalence.json`, `queue_*.json` и `pytest.txt`. Диагностические серии сохранены отдельно и не смешиваются с итоговыми.
