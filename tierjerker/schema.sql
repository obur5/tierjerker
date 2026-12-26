-- Run as the archive database owner, never as the runtime login.
BEGIN;
CREATE SCHEMA IF NOT EXISTS tierjerker;
CREATE TABLE IF NOT EXISTS tierjerker.archives (
    origin text PRIMARY KEY CHECK (origin ~ '^[a-f0-9]{32}$')
);
CREATE TABLE IF NOT EXISTS tierjerker.samples (
    origin text NOT NULL REFERENCES tierjerker.archives(origin),
    batch text NOT NULL CHECK (batch ~ '^[a-f0-9]{64}$'),
    entity text COLLATE "C" NOT NULL,
    ts bigint NOT NULL,
    value text NOT NULL,
    PRIMARY KEY (origin, batch, ts, entity)
);
CREATE INDEX IF NOT EXISTS samples_entity_time ON tierjerker.samples (origin, entity, ts);
COMMIT;
