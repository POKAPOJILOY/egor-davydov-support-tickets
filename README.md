# Заявки в службу поддержки

Курсовой проект Давыдова Егора Михайловича, группа БИСТ-24-ПО-2. Дисциплина — «Оптимизация клиент-серверных приложений». Персональный префикс: `egor_davydov`.

Репозиторий проекта: <https://github.com/POKAPOJILOY/egor-davydov-support-tickets>.

Готовая пояснительная записка: [DOCX](<docs/Курсовая работа. Заявки в службу поддержки. Давыдов Егор Михайлович.docx>). Сценарий нагрузочного испытания: [load/k6.js](load/k6.js).

## Получение проекта

```bash
git clone https://github.com/POKAPOJILOY/egor-davydov-support-tickets.git
cd egor-davydov-support-tickets
```

## Что реализовано

- Роли `user` и `support`: автор видит только свои заявки, сотрудник — все.
- Список с поиском, фильтрами, сортировкой и пагинацией; карточка с перепиской; создание заявки; смена статуса; сводка по категориям.
- Норматив первого ответа и нарушения срока для открытых заявок.
- bcrypt и подписанная `HttpOnly`-сессия.
- Два взаимозаменяемых алгоритма сводки: исходный `naive` и оптимизированный `grouped`.
- Дополнительные индексы списка, которые можно отключить для исходного эксперимента.
- Синхронная SMTP-доставка или RabbitMQ + отдельный worker.
- Постоянные `notification_events` и `notification_receipts`: повторный `event_id` не создаёт второе письмо.
- 35 автоматических тестов, k6, py-spy и сырые результаты в `evidence/`.

## Быстрый запуск в Docker

Нужны Docker и Docker Compose. Команды выполняются из корня репозитория.

```bash
docker compose up --build -d
docker compose run --rm app python -m support.seed --dataset work --reset
```

Открыть `http://localhost:8000`. Учётные записи после наполнения:

- сотрудник: `demo` / `demo12345`;
- пользователь: `user` / `user12345`.

Swagger: `http://localhost:8000/docs`. RabbitMQ Management: `http://localhost:15672` (`egor_davydov` / `egor_davydov_mq`).

`--reset` удаляет данные только в выделенной учебной базе. Не используйте эту команду для базы с нужными данными. Пароли и секрет в Compose предназначены только для локального учебного стенда.

Для малого набора:

```bash
docker compose run --rm app python -m support.seed --dataset small --reset
```

Остановка без удаления данных:

```bash
docker compose down
```

## Локальный запуск без Docker

Нужны Python 3.12, PostgreSQL 15 и RabbitMQ 3.10. Создайте отдельную базу и виртуальное окружение, затем:

```bash
python -m pip install -r requirements.txt
cp .env.example .env
# Экспортируйте значения из .env в среду или загрузите их своим способом.
python -m support.seed --dataset small --reset
python -m uvicorn support.main:app --host 127.0.0.1 --port 8000
```

Во втором терминале для режима очереди:

```bash
python -m support.worker
```

Для локального SMTP-приёмника доказательств:

```bash
python scripts/smtp_sink.py
```

По умолчанию он слушает `127.0.0.1:25025` и сохраняет настоящие `.eml` и JSON в `evidence/mailbox/`.

## Переменные окружения

Основные настройки приведены в `.env.example`.

| Переменная | Назначение |
|---|---|
| `DATABASE_URL` | Строка подключения SQLAlchemy к PostgreSQL. |
| `SESSION_SECRET` | Секрет подписи сессионной cookie; для развёртывания заменить на случайное значение. |
| `SESSION_COOKIE` | Имя сессионной cookie, по умолчанию `egor_davydov_session`. |
| `SUMMARY_STRATEGY` | Алгоритм сводки: `naive` или `grouped`. |
| `ENABLE_OPTIMIZED_INDEXES` | Создание дополнительных индексов при запуске: `1` или `0`. |
| `NOTIFICATION_MODE` | Доставка уведомлений: `sync` или `queue`. |
| `RABBITMQ_URL`, `QUEUE_NAME` | Подключение к RabbitMQ и имя постоянной очереди. |
| `SMTP_HOST`, `SMTP_PORT`, `MAIL_FROM` | Параметры SMTP и адрес отправителя. |
| `EVIDENCE_DIR` | Каталог сохранения писем и результатов проверок. |
| `ECHO_SQL` | Вывод SQL в журнал: `1` или `0`. |
| `TEST_DATABASE_URL` | Отдельная база для автоматических тестов. |

## Контракт REST API

| Метод и путь | Назначение |
|---|---|
| `POST /api/auth/login` | Вход по логину и паролю. |
| `POST /api/auth/logout` | Выход и удаление сессии. |
| `GET /api/auth/me` | Текущий пользователь. |
| `GET /api/categories` | Список категорий и нормативов ответа. |
| `GET /api/tickets` | Список с поиском, фильтрами, сортировкой и пагинацией. |
| `POST /api/tickets` | Создание заявки. |
| `GET /api/tickets/{ticket_id}` | Карточка заявки и комментарии. |
| `POST /api/tickets/{ticket_id}/comments` | Добавление комментария. |
| `PATCH /api/tickets/{ticket_id}/status` | Изменение статуса сотрудником поддержки. |
| `GET /api/summary` | Сводка открытых заявок и нарушений по категориям. |
| `GET /api/health` | Проверка приложения и подключения к базе. |

Параметры запросов и схемы ответов доступны в Swagger по адресу `/docs` после запуска.

## Тесты

Тесты используют отдельную базу. По умолчанию это `egor_davydov_test` на `127.0.0.1:55432`; для другого стенда задайте `TEST_DATABASE_URL`.

```bash
TEST_DATABASE_URL='postgresql+psycopg://egor_davydov@127.0.0.1:55432/egor_davydov_test' python -m pytest -q
```

Фактический итоговый прогон: **35 passed in 33.45s**. Полный вывод: `evidence/pytest.txt`.

## Воспроизведение эксперимента

Все команды ниже предполагают запущенное приложение на `127.0.0.1:8000` и рабочее наполнение. Сырые выборки не удаляются из JSON.

### 1. Исходная схема и алгоритм

Остановите текущее приложение, задайте `SUMMARY_STRATEGY=naive`, `ENABLE_OPTIMIZED_INDEXES=0`, затем:

```bash
python scripts/sql_experiment.py --stage before --repetitions 20
python scripts/measure_initial.py --label work_naive_clean --repetitions 20
```

`--stage before` удаляет оба дополнительных индекса и оставляет только первичный ключ `tickets`. Это важно для чистого сравнения.

### 2. Группировка и индексы

```bash
python scripts/sql_experiment.py --stage grouped --repetitions 20
python scripts/sql_experiment.py --stage after --repetitions 20
```

Перезапустите приложение с `SUMMARY_STRATEGY=grouped` и `ENABLE_OPTIMIZED_INDEXES=1`, затем:

```bash
python scripts/measure_initial.py --label work_optimized_final --repetitions 20
```

Частичный индекс `ix_tickets_open_summary` проверялся, но не включён: при большой доле открытых строк PostgreSQL выбирал последовательное сканирование. В окончательной версии оставлены `ix_tickets_created_id` и `ix_tickets_status_created`.

### 3. Нагрузка k6

Установите k6 0.54.0. Для мониторинга передайте PID приложения и основного процесса PostgreSQL:

```bash
export DATABASE_URL='postgresql+psycopg://egor_davydov@127.0.0.1:55432/egor_davydov_support'
python scripts/run_k6.py --label optimized --profile mixed \
  --rates 1 2 4 8 16 32 64 --duration 30s --max-ticket-id 60000 \
  --app-pid APP_PID --postgres-pid POSTGRES_PID --stop-on-fail
python scripts/run_k6.py --label optimized --profile heavy \
  --rates 1 2 4 8 16 32 64 128 --duration 30s --max-ticket-id 60000 \
  --app-pid APP_PID --postgres-pid POSTGRES_PID --stop-on-fail
```

В пороговую метрику `load_http_duration` входят только рабочие запросы; вход в `setup()` не искажает p95. Критерий: p95 < 500 мс, неожиданные ошибки < 1 %, `dropped_iterations = 0`.

### 4. Очередь и SMTP

Для синхронной серии запустите приложение с `NOTIFICATION_MODE=sync`:

```bash
python scripts/queue_experiment.py --stage sync --count 5
```

Переключитесь на `NOTIFICATION_MODE=queue`, остановите worker:

```bash
python scripts/queue_experiment.py --stage accumulate --count 5
```

Запустите worker и выполните:

```bash
python scripts/queue_experiment.py --stage drain
python scripts/queue_experiment.py --stage queue_live --count 5
python scripts/queue_experiment.py --stage duplicate
```

Проверяются реальные SMTP-файлы, глубина очереди, `delivery_count`, единственная квитанция и неизменный `Message-ID` при повторной публикации.

### 5. Профилирование

Пример для отдельного процесса на порту 8001:

```bash
py-spy record --rate 50 --duration 45 --format flamegraph \
  --output evidence/profile_naive_50.svg -- \
  python -m uvicorn support.main:app --host 127.0.0.1 --port 8001 --workers 1
```

Во время записи запустите heavy-профиль k6. Итоговый профиль: 50 Гц, 45 секунд, 1069 снимков, 0 ошибок чтения, без предупреждений об отставании.

## Фактические результаты

Локальный стенд: Python 3.12, PostgreSQL 15.20, RabbitMQ 3.10.8, k6 0.54.0; один процесс uvicorn. Данные получены 15–16 декабря 2026 года. Время в JSON указано в UTC.

| Операция | До: p50 / p95, мс | После: p50 / p95, мс |
|---|---:|---:|
| Список заявок | 39,04 / 44,01 | 7,74 / 9,38 |
| Карточка | 20,34 / 22,38 | 19,46 / 20,60 |
| Сводка | 599,15 / 633,76 | 21,07 / 23,08 |

| Профиль | До оптимизации | После оптимизации |
|---|---|---|
| Смешанный | Уже 1 зап./с: p95 = 614,15 мс, порог не пройден | 32 зап./с: p95 = 23,44 мс, 961 запрос, 0 ошибок, 0 пропусков |
| Только сводка | Уже 1 зап./с: p95 = 631,25 мс, порог не пройден | 64 зап./с: p95 = 30,94 мс, 1920 запросов, 0 ошибок, 0 пропусков |

В расширенной серии смешанный профиль на 64 зап./с оказался нестабильным (21 пропущенная итерация), поэтому устойчивым пределом принят 32 зап./с. Heavy на 128 зап./с не прошёл: p95 = 30 759,52 мс, доля неожиданных ошибок 10,79 %, 3278 пропусков. Эти неудачные ступени также сохранены и не скрываются.

Очередь в малой серии не дала формального выигрыша по медиане HTTP (58,44 мс синхронно против 59,09 мс при работающем worker): публикация в RabbitMQ сама требует времени. Её подтверждённое преимущество — разделение сохранения статуса и SMTP-доставки: при остановленном worker накопились 5 сообщений, после запуска все 5 были обработаны, очередь стала пустой. Повторный `event_id` изменил `delivery_count` с 1 до 2, но оставил одну квитанцию и прежний `Message-ID`.

## Структура

- `support/` — приложение, бизнес-правила, модели, шаблоны и worker.
- `tests/` — 35 модульных и контрактных тестов.
- `scripts/` — наполнение, HTTP-замеры, SQL, k6, SMTP и очередь.
- `load/k6.js` — смешанный и heavy-профили.
- `migrations/` — окончательные индексы.
- `evidence/` — сырые JSON, журналы, планы, профили и снимки интерфейса.

Все заявленные числа можно проверить по соответствующим JSON в `evidence/`; для отчёта используются `*_clean`, `*_final`, `queue_*.json`, `summary_equivalence.json` и `pyspy50.log`.
