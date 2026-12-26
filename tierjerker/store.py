"""Local index + immutable, content-addressed gzip batches on a dedicated share."""

import gzip
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from pathlib import Path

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
    """)
    return db


def insert(db, rows):
    with db:
        db.executemany("INSERT OR IGNORE INTO samples VALUES(?,?,?)", rows)


def archive_dir(mount, origin):
    if not re.fullmatch("[A-Za-z0-9_-]{1,64}", mount or ""):
        raise ValueError("Dedicated media mount required")
    if not re.fullmatch("[a-f0-9]{32}", origin or ""):
        raise ValueError("Invalid archive id")
    path = Path("/media") / mount
    if path.is_symlink() or not path.is_mount():
        raise OSError("NAS mount unavailable")
    marker = path / ".equipment-history"
    if marker.is_symlink() or marker.read_text().strip() != origin:
        raise OSError("Wrong NAS volume")
    return path


def filename(root, digest):
    if not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("Invalid batch")
    return root / ("equipment-" + digest + ".json.gz")


def read_batch(root, digest):
    path = filename(root, digest)
    if path.is_symlink():
        raise OSError("Unexpected link")
    with gzip.open(path, "rb") as f:
        raw = f.read(4_000_001)
    if len(raw) > 4_000_000 or hashlib.sha256(raw).hexdigest() != digest:
        raise OSError("Archive verification failed")
    return json.loads(raw)


def move(db, root, origin, before, hook=None):
    rows = db.execute(
        """SELECT * FROM samples WHERE ts<?
        ORDER BY ts,entity LIMIT 4000""",
        (before,),
    ).fetchall()
    if not rows:
        return 0
    raw = json.dumps([origin, rows], separators=(",", ":")).encode()
    digest = hashlib.sha256(raw).hexdigest()
    final = filename(root, digest)
    if not final.exists():
        with tempfile.NamedTemporaryFile(dir=root, delete=False) as f:
            temp = Path(f.name)
            try:
                f.write(gzip.compress(raw, mtime=0))
                f.flush()
                os.fsync(f.fileno())
            except BaseException:
                temp.unlink(missing_ok=True)
                raise
        try:
            os.replace(temp, final)
        finally:
            temp.unlink(missing_ok=True)
    if read_batch(root, digest)[0] != origin:
        raise OSError("Wrong archive")
    if hook:
        hook()
    with db:
        db.execute(
            "INSERT OR IGNORE INTO batches VALUES(?,?,?,?,?)",
            (digest, origin, rows[0][1], rows[-1][1], len(rows)),
        )
        return db.executemany(
            "DELETE FROM samples WHERE entity=? AND ts=? AND value=?", rows
        ).rowcount


def expire(db, root, origin, cutoff):
    # Delete only this installation's indexed, fully expired, verified files.
    for (digest,) in db.execute(
        "SELECT digest FROM batches WHERE origin=? AND last<?", (origin, cutoff)
    ).fetchall():
        read_batch(root, digest)
        filename(root, digest).unlink()
        with db:
            db.execute("DELETE FROM batches WHERE digest=?", (digest,))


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
            "SELECT digest,origin FROM batches WHERE first<? AND last>=?", (end, start)
        ).fetchall()
    finally:
        db.rollback()
    for digest, origin in batches:
        try:
            owner, samples = read_batch(resolve(origin), digest)
            if owner != origin:
                raise ValueError("Wrong archive")
            for key, ts, value in samples:
                if key == entity and start <= ts < end:
                    rows.setdefault(ts, value)
        except (OSError, ValueError, EOFError):
            return sorted(rows.items()), False
    return sorted(rows.items()), True
