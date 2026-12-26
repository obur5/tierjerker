"""Hot SQLite cache and backend-independent batch journal."""

import hashlib
import sqlite3

from adapters import encode

DAY = 86400 * 1000000


def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=FULL")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS samples(
      entity TEXT, ts INTEGER, value TEXT, PRIMARY KEY(entity,ts));
    CREATE INDEX IF NOT EXISTS age ON samples(ts);
    CREATE TABLE IF NOT EXISTS batches(
      digest TEXT PRIMARY KEY, origin TEXT, first INTEGER, last INTEGER, n INTEGER);
    CREATE TABLE IF NOT EXISTS routes(digest TEXT PRIMARY KEY, backend TEXT NOT NULL);
    """)
    return db


def insert(db, rows):
    with db:
        db.executemany("INSERT OR IGNORE INTO samples VALUES(?,?,?)", rows)


def move(db, adapter, origin, before, hook=None):
    rows = db.execute(
        """SELECT * FROM samples WHERE ts<?
        ORDER BY ts,entity LIMIT 4000""",
        (before,),
    ).fetchall()
    if not rows:
        return 0
    digest = hashlib.sha256(encode(origin, rows)).hexdigest()
    prior = db.execute(CATALOG + "WHERE b.digest=?", (digest,)).fetchone()
    if prior and prior[2] != adapter.name:
        # The exact batch was backfilled after a backend switch. Keep local
        # rows until the caller can verify the original destination.
        raise ValueError("Batch already belongs to another backend")
    adapter.write(origin, digest, rows)
    verified(adapter, origin, digest)
    if hook:
        hook()
    with db:
        db.execute(
            "INSERT OR IGNORE INTO batches VALUES(?,?,?,?,?)",
            (digest, origin, rows[0][1], rows[-1][1], len(rows)),
        )
        db.execute("INSERT OR IGNORE INTO routes VALUES(?,?)", (digest, adapter.name))
        return db.executemany(
            "DELETE FROM samples WHERE entity=? AND ts=? AND value=?", rows
        ).rowcount


def verified(adapter, origin, digest):
    rows = adapter.read(origin, digest)
    if hashlib.sha256(encode(origin, rows)).hexdigest() != digest:
        raise OSError("Archive contents differ")
    return rows


CATALOG = """SELECT b.digest,b.origin,COALESCE(r.backend,'filesystem')
FROM batches b LEFT JOIN routes r USING(digest) """


def expire(db, resolve, cutoff):
    for digest, origin, name in db.execute(
        CATALOG + "WHERE last<?", (cutoff,)
    ).fetchall():
        adapter = resolve(name, origin)
        try:
            verified(adapter, origin, digest)
        except FileNotFoundError:
            # A crash after unlink can leave an already expired entry.
            pass
        else:
            adapter.remove(origin, digest)
        with db:
            db.execute("DELETE FROM batches WHERE digest=?", (digest,))
            db.execute("DELETE FROM routes WHERE digest=?", (digest,))


def history(db, resolve, entity, start, end):
    db.execute("BEGIN")
    try:
        rows = dict(
            db.execute(
                "SELECT ts,value FROM samples WHERE entity=? AND ts>=? AND ts<?",
                (entity, start, end),
            )
        )
        batches = db.execute(
            CATALOG + "WHERE first<? AND last>=?", (end, start)
        ).fetchall()
    finally:
        db.rollback()
    for digest, origin, name in batches:
        try:
            samples = verified(resolve(name, origin), origin, digest)
            for key, ts, value in samples:
                if key == entity and start <= ts < end:
                    rows.setdefault(ts, value)
        except (OSError, ValueError, EOFError):
            return sorted(rows.items()), False
    return sorted(rows.items()), True


class WriteBuffer:
    """Batch live readings in the asyncio thread. Never discard a failed write."""

    def __init__(self, db, interval):
        self.db = db
        self.interval = interval
        self.pending = []

    def add(self, row):
        if len(self.pending) >= 4096:
            self.flush()
        self.pending.append(row)
        if self.interval == 0:
            self.flush()

    def flush(self):
        if self.pending:
            insert(self.db, self.pending)
            self.pending.clear()


def archive_start(options, end):
    if options.get("keep_archive", False):
        return 0
    return end - options["expire_days"] * DAY
