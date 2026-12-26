"""Supervisor-only app. Only the separate PostgreSQL archive accepts SQL writes."""

import asyncio
import datetime as dt
import json
import os
import re
import signal
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import store
from adapters import adapters, selected
from aiohttp import ClientError, ClientSession, ClientTimeout, web

DB = "/data/history.db"
API = "http://supervisor/core/api"
status = {"stream": "starting", "sync": "pending", "archive": "pending"}


def now():
    return time.time_ns() // 1000


def sample(item):
    value = item["state"]
    if len(value) > 48 or not re.fullmatch(
        r"(?:-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|unknown|unavailable)", value
    ):
        return None
    stamp = dt.datetime.fromisoformat(item["last_updated"])
    return item["entity_id"], round(stamp.timestamp() * 1e6), value


def iso(ts):
    return dt.datetime.fromtimestamp(ts / 1e6, dt.UTC).isoformat()


async def flush_periodically(buffer):
    while True:
        await asyncio.sleep(buffer.interval or 300)
        try:
            buffer.flush()
        except sqlite3.Error as exc:
            print("Cache flush failed", type(exc).__name__)


async def listen(client, token, buffer, ids):
    while True:
        try:
            async with client.ws_connect(
                "ws://supervisor/core/websocket", heartbeat=45
            ) as ws:
                await ws.receive_json()
                await ws.send_json({"type": "auth", "access_token": token})
                if (await ws.receive_json())["type"] != "auth_ok":
                    raise RuntimeError("Authentication failed")
                await ws.send_json(
                    {"type": "subscribe_events", "event_type": "state_changed", "id": 1}
                )
                if not (await ws.receive_json()).get("success"):
                    raise RuntimeError("Subscription failed")
                status["stream"] = "connected"
                while True:
                    event = (await ws.receive_json())["event"]["data"]
                    item = event.get("new_state")
                    if item and item["entity_id"] in ids and (row := sample(item)):
                        buffer.add(row)
        except (
            ClientError,
            OSError,
            RuntimeError,
            ValueError,
            TypeError,
            KeyError,
            EOFError,
            sqlite3.Error,
        ) as exc:
            status["stream"] = "retrying " + type(exc).__name__
            print(status["stream"])
            await asyncio.sleep(15)


async def backfill(client, token, db, ids, days):
    end = now()
    for day in range(days):
        right = end - day * store.DAY
        left = right - store.DAY
        async with client.get(
            API + "/history/period/" + iso(left),
            headers={"Authorization": "Bearer " + token},
            params={
                "filter_entity_id": ",".join(ids),
                "end_time": iso(right),
                "skip_initial_state": "1",
                "significant_changes_only": "0",
                "no_attributes": "1",
            },
            timeout=ClientTimeout(total=45),
        ) as resp:
            resp.raise_for_status()
            data = await resp.json()
        rows = [
            row
            for group in data
            for x in group
            if x["entity_id"] in ids and (row := sample(x)) and left <= row[1] < right
        ]
        store.insert(db, rows)
        await asyncio.sleep(1)


def maintain(options):
    with closing(store.connect(DB)) as db:
        ts = now()
        backend = selected(options)
        if backend == "local":
            if db.execute("SELECT 1 FROM batches LIMIT 1").fetchone():
                raise ValueError("Existing archive needs a backend")
            with db:
                db.execute(
                    "DELETE FROM samples WHERE ts<?",
                    (ts - options["local_days"] * store.DAY,),
                )
            return "local rolling cache only"
        with adapters(options) as resolve:
            origin = options.get("archive_id")
            adapter = resolve(backend, origin)
            total = 0
            for _ in range(32):
                moved = store.move(
                    db, adapter, origin, ts - options["local_days"] * store.DAY
                )
                if not moved:
                    break
                total += moved
            if not options.get("keep_archive", False):
                store.expire(db, resolve, store.archive_start(options, ts))
            return f"{backend} connected · {total} moved in last run"


async def housekeeping(options):
    while True:
        try:
            status["archive"] = await asyncio.to_thread(maintain, options)
        except (
            ClientError,
            OSError,
            RuntimeError,
            ValueError,
            TypeError,
            KeyError,
            EOFError,
            sqlite3.Error,
        ) as exc:
            status["archive"] = "paused " + type(exc).__name__
        print("Archive:", status["archive"])
        await asyncio.sleep(3600)


async def sync(client, token, db, ids, days):
    while True:
        try:
            await backfill(client, token, db, ids, days)
            status["sync"] = "completed " + iso(now())
            print("Sync:", status["sync"])
            days = min(1, days)
            await asyncio.sleep(3600)
        except (
            ClientError,
            OSError,
            RuntimeError,
            ValueError,
            TypeError,
            KeyError,
            EOFError,
            sqlite3.Error,
        ) as exc:
            status["sync"] = "retrying " + type(exc).__name__
            print(status["sync"])
            await asyncio.sleep(300)


async def main():
    options = json.loads(Path("/data/options.json").read_text())
    ids = sorted(set(options["sensors"]))
    if not 1 <= len(ids) <= 12 or any(
        not re.fullmatch("sensor[.][a-z0-9_]{1,180}", s) for s in ids
    ):
        raise ValueError("Configure 1–12 sensor IDs before starting")
    if (
        not 0
        <= options["backfill_days"]
        <= options["local_days"]
        < options["expire_days"]
        <= 89
    ):
        raise ValueError("Require backfill_days <= local_days < expire_days <= 89")
    token = os.environ["SUPERVISOR_TOKEN"]
    db = store.connect(DB)
    buffer = store.WriteBuffer(db, options.get("flush_seconds", 0))

    async def index(request):
        counts = dict(db.execute("SELECT entity,count(*) FROM samples GROUP BY entity"))
        links = "".join(
            f'<li><a href="./history?entity={s}">{s}</a> · <a href="./history?entity={s}&amp;local=1">Local only</a> ({counts.get(s, 0)} saved locally)</li>'
            for s in ids
        )
        return web.Response(
            content_type="text/html",
            text=f"""<!doctype html>
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <style>body{{font:16px/1.7 system-ui;max-width:55rem;margin:5vw;color:#20394a}}
        a{{color:#006e85}}li{{overflow-wrap:anywhere}}</style>
        <h1>Tier Jerker</h1><p>Live stream · {status["stream"]}<br>
        Buffered · {len(buffer.pending)} readings<br>
        History sync · {status["sync"]}<br>Archive · {status["archive"]}</p>
        <h2>Download CSV</h2><ul>{links}</ul>
        <p>UTC timestamps and sensor values only. Gaps may occur during outages.
        A missing archive returns an error. Add &amp;local=1 to request only local samples.</p>""",
        )

    async def export(request):
        entity = request.query.get("entity")
        if entity not in ids:
            raise web.HTTPNotFound()

        pending = {ts: v for key, ts, v in buffer.pending if key == entity}
        local_only = request.query.get("local") == "1"

        def read():
            with closing(store.connect(DB)) as reader:
                end = now()
                if local_only:
                    return reader.execute(
                        "SELECT ts,value FROM samples WHERE entity=? ORDER BY ts",
                        (entity,),
                    ).fetchall(), True
                with adapters(options) as resolve:
                    return store.history(
                        reader,
                        resolve,
                        entity,
                        store.archive_start(options, end),
                        end,
                    )

        try:
            rows, complete = await asyncio.to_thread(read)
        except (OSError, KeyError, ValueError):
            rows, complete = [], False
        if not complete:
            raise web.HTTPServiceUnavailable(
                text="Archive unavailable. Retry or add &local=1."
            )
        if pending:
            pending.update(rows)
            rows = sorted(pending.items())
        return web.Response(
            text="utc,value\n" + "".join(f"{iso(t)},{value}\n" for t, value in rows),
            content_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{entity}.csv"'},
        )

    @web.middleware
    async def ingress(request, handler):
        if request.remote != "172.30.32.2":
            raise web.HTTPForbidden()
        return await handler(request)

    app = web.Application(middlewares=[ingress])
    app.router.add_get("/", index)
    app.router.add_get("/history", export)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", 8099).start()
    async with ClientSession(timeout=ClientTimeout(total=None)) as client:
        task = asyncio.current_task()
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
        try:
            await asyncio.gather(
                listen(client, token, buffer, ids),
                sync(client, token, db, ids, options["backfill_days"]),
                housekeeping(options),
                flush_periodically(buffer),
            )
        except asyncio.CancelledError:
            pass
        finally:
            buffer.flush()
            await runner.cleanup()
            db.close()


if __name__ == "__main__":
    asyncio.run(main())
