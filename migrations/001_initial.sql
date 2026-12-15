CREATE SCHEMA IF NOT EXISTS egor_davydov;
SET search_path TO egor_davydov;

-- Таблицы создаются через SQLAlchemy: python -m support.seed --dataset small --reset.
-- Дополнительные индексы намеренно не создаются на первом этапе эксперимента.
-- Индексы второго этапа находятся в 002_optimized_indexes.sql.
