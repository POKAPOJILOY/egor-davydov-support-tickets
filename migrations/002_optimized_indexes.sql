SET search_path TO egor_davydov;

CREATE INDEX IF NOT EXISTS ix_tickets_created_id
ON tickets (created_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS ix_tickets_status_created
ON tickets (status, created_at DESC, id DESC);

-- ix_tickets_open_summary проверялся отдельно, но не включён:
-- при 45 % открытых строк PostgreSQL обоснованно выбирает Seq Scan.
