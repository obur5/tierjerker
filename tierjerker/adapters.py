"""Archive implementations. A write must commit before returning."""

import base64
import gzip
import hashlib
import json
import os
import re
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Protocol


class Archive(Protocol):
    name: str

    def write(self, origin, digest, rows): ...
    def read(self, origin, digest): ...
    def remove(self, origin, digest): ...


def encode(origin, rows):
    return json.dumps([origin, rows], separators=(",", ":")).encode()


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


class Filesystem:
    name = "filesystem"

    def __init__(self, root):
        self.root = root

    def read(self, origin, digest):
        owner, rows = read_batch(self.root, digest)
        if owner != origin:
            raise OSError("Wrong archive")
        return rows

    def remove(self, origin, digest):
        filename(self.root, digest).unlink(missing_ok=True)

    def write(self, origin, digest, rows):
        root = self.root
        raw = encode(origin, rows)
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


class PostgreSQL:
    name = "postgresql"

    def __init__(self, conn):
        self.conn = conn

    def write(self, origin, digest, rows):
        with self.conn.transaction():
            self.conn.execute("SET LOCAL synchronous_commit=on")
            self.conn.execute(
                """
                INSERT INTO tierjerker.samples(origin,batch,entity,ts,value)
                SELECT %s,%s,x->>0,(x->>1)::bigint,x->>2
                FROM jsonb_array_elements(%s::jsonb) x
                ON CONFLICT DO NOTHING""",
                (origin, digest, json.dumps(rows)),
            )

    def read(self, origin, digest):
        rows = self.conn.execute(
            """
            SELECT entity,ts,value FROM tierjerker.samples
            WHERE origin=%s AND batch=%s ORDER BY ts,entity COLLATE "C"
            """,
            (origin, digest),
        ).fetchall()
        if not rows:
            raise FileNotFoundError("Missing PostgreSQL batch")
        return rows

    def remove(self, origin, digest):
        self.conn.execute(
            "DELETE FROM tierjerker.samples WHERE origin=%s AND batch=%s",
            (origin, digest),
        )


@contextmanager
def postgres(options):
    import psycopg

    hosts = [s.strip() for s in options.get("pg_hosts", "").split(",")]
    if not all(re.fullmatch(r"[a-zA-Z0-9.:-]+", s) for s in hosts):
        raise ValueError("Invalid hosts")
    with tempfile.TemporaryDirectory() as tmp:
        ca = options.get("pg_ca_base64")
        root = "/etc/ssl/certs/ca-certificates.crt"
        if ca:
            pem = Path(tmp) / "ca.pem"
            pem.write_bytes(base64.b64decode(ca, validate=True))
            root = str(pem)
        try:
            with psycopg.connect(
                host=",".join(hosts),
                port=options["pg_port"],
                dbname=options["pg_database"],
                user=options["pg_user"],
                password=options["pg_password"],
                sslmode="verify-full",
                sslrootcert=root,
                target_session_attrs="read-write",
                connect_timeout=5,
                application_name="TierJerker",
                autocommit=True,
                options="-c statement_timeout=30000 -c lock_timeout=3000",
            ) as conn:
                if not conn.execute(
                    "SELECT 1 FROM tierjerker.archives WHERE origin=%s",
                    (options["archive_id"],),
                ).fetchone():
                    raise ValueError("Unknown PostgreSQL archive")
                yield PostgreSQL(conn)
        except psycopg.Error as exc:
            raise OSError("PostgreSQL unavailable") from exc


def selected(options):
    backend = options.get("backend", "auto")
    if backend == "auto":
        if options.get("archive_mount"):
            return "filesystem"
        if options.get("pg_hosts") or options.get("archive_id"):
            raise ValueError("Incomplete archive settings")
        return "local"
    if backend not in ("local", "filesystem", "postgresql"):
        raise ValueError("Unknown backend")
    return backend


@contextmanager
def adapters(options):
    cache: dict[str, Archive] = {}
    with ExitStack() as stack:

        def resolve(name, origin):
            if origin != options.get("archive_id") or not re.fullmatch(
                "[a-f0-9]{32}", origin or ""
            ):
                raise ValueError("Wrong archive ID")
            if name not in cache:
                if name == "filesystem":
                    cache[name] = Filesystem(
                        archive_dir(options.get("archive_mount"), origin)
                    )
                elif name == "postgresql":
                    cache[name] = stack.enter_context(postgres(options))
                else:
                    raise ValueError("Unsupported adapter")
            return cache[name]

        yield resolve
