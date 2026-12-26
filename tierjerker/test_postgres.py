"""Run against a disposable database with schema.sql installed."""

import os
import tempfile
import unittest
import uuid
from pathlib import Path

import store
from adapters import Filesystem, PostgreSQL


def exercise(conn, origin):
    pg = PostgreSQL(conn)
    with tempfile.TemporaryDirectory() as work:
        fs = Filesystem(Path(work))
        db = store.connect(Path(work) / "cache")

        def resolve(name, key):
            return {"filesystem": fs, "postgresql": pg}[name]

        try:
            values = [
                ("sensor.test_a", 1, "100"),
                ("sensor.test_a", 2, "5.50"),
                ("sensor.test_b", 2, "unknown"),
                ("sensor.test_a", 3, "1"),
            ]
            store.insert(db, values)
            store.move(db, fs, origin, 2)

            def crash():
                raise InterruptedError()

            try:
                store.move(db, pg, origin, 3, crash)
            except InterruptedError:
                pass
            else:
                raise AssertionError("Expected simulated crash")
            assert db.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 3
            moved = store.move(db, pg, origin, 3)
            assert moved == 2
            rows, ok = store.history(db, resolve, "sensor.test_a", 0, 4)
            assert ok and rows == [(1, "100"), (2, "5.50"), (3, "1")]
            store.expire(db, resolve, 3)
            assert not db.execute("SELECT * FROM batches").fetchall()
        finally:
            db.close()


@unittest.skipUnless(os.environ.get("TEST_PG_DSN"), "Requires disposable PostgreSQL")
class PostgreSQLTests(unittest.TestCase):
    def test_mixed_retry_and_expire(self):
        import psycopg

        with psycopg.connect(os.environ["TEST_PG_DSN"], autocommit=True) as conn:
            origin = uuid.uuid4().hex
            conn.execute("INSERT INTO tierjerker.archives VALUES (%s)", (origin,))
            exercise(conn, origin)
            assert (
                conn.execute(
                    "SELECT count(*) FROM tierjerker.samples WHERE origin=%s", (origin,)
                ).fetchone()[0]
                == 0
            )
            conn.execute("DELETE FROM tierjerker.archives WHERE origin=%s", (origin,))
