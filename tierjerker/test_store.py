import tempfile
import unittest
from pathlib import Path

import store
from adapters import Filesystem, archive_dir, selected


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = store.connect(self.root / "db")
        self.addCleanup(self.db.close)
        self.rows = [("a", 1, "1"), ("a", 2, "2"), ("a", 3, "3"), ("b", 1, "1")]
        store.insert(self.db, self.rows)

    def read(self):
        return store.history(self.db, lambda *_: Filesystem(self.root), "a", 1, 4)

    def test_span(self):
        expected = self.read()
        self.assertEqual(store.move(self.db, Filesystem(self.root), "test", 3), 3)
        self.assertEqual(self.read(), expected)
        self.assertEqual(
            self.db.execute("select count(*) from samples").fetchone()[0], 1
        )
        store.expire(self.db, lambda *_: Filesystem(self.root), 3)
        self.assertEqual(self.read(), ([(3, "3")], True))

    def test_crash(self):
        def fail():
            raise RuntimeError()

        with self.assertRaises(RuntimeError):
            store.move(self.db, Filesystem(self.root), "test", 3, fail)
        self.assertEqual(
            self.db.execute("select count(*) from samples").fetchone()[0], 4
        )
        store.move(self.db, Filesystem(self.root), "test", 3)
        self.assertEqual(len(list(self.root.glob("*.gz"))), 1)
        self.assertEqual(len(self.read()[0]), 3)

    def test_corruption(self):
        store.move(self.db, Filesystem(self.root), "test", 3)
        next(self.root.glob("*.gz")).write_bytes(b"bad")
        self.assertFalse(self.read()[1])

    def test_offline(self):
        with self.assertRaises(OSError):
            store.move(self.db, Filesystem(self.root / "gone"), "test", 3)
        self.assertEqual(len(self.read()[0]), 3)

    def test_mount_guard(self):
        with self.assertRaises(ValueError):
            archive_dir("../etc", "a" * 32)
        with self.assertRaises(OSError):
            archive_dir("missing_store", "a" * 32)

    def test_legacy(self):
        self.assertEqual(selected({"archive_mount": "old"}), "filesystem")
        self.assertEqual(selected({}), "local")
        with self.assertRaises(ValueError):
            selected({"pg_hosts": "example.com"})
        expected = self.read()
        store.move(self.db, Filesystem(self.root), "test", 3)
        with self.db:
            self.db.execute("DELETE FROM routes")
        self.assertEqual(self.read(), expected)

    def test_bad_readback(self):
        class Bad(Filesystem):
            def read(self, origin, digest):
                return []

        with self.assertRaises(OSError):
            store.move(self.db, Bad(self.root), "test", 3)
        self.assertEqual(len(self.read()[0]), 3)
