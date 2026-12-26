"""Local chart queries. No archive or Home Assistant imports."""

import math
import sqlite3
from contextlib import closing
from itertools import groupby
from pathlib import Path

HOUR = 3600_000_000
RANGES = (1, 6, 24, 168, 720, 1440)


def group(entity, device):
    key = entity.lower()
    if device == "temperature" or "temperature" in key:
        return "Temperature"
    if device == "battery" or "battery" in key or key.endswith("_soc"):
        return "Battery"
    if any(x in key for x in ("solar", "_pv", "_production", "photovoltaic")):
        return "Solar"
    if device in ("energy", "power") or "energy" in key or "power" in key:
        return "Energy"
    return "Other"


def setup(db):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS labels(
        entity TEXT PRIMARY KEY, name TEXT, unit TEXT, category TEXT)""")


def label(db, entity, attrs):
    name = str(attrs.get("friendly_name") or entity[7:].replace("_", " "))[:140]
    unit = str(attrs.get("unit_of_measurement") or "")[:30]
    category = group(entity, attrs.get("device_class"))
    with db:
        db.execute(
            """INSERT INTO labels VALUES(?,?,?,?)
        ON CONFLICT(entity) DO UPDATE SET name=excluded.name,unit=excluded.unit,category=excluded.category
        WHERE (name,unit,category) IS NOT (excluded.name,excluded.unit,excluded.category)""",
            (entity, name, unit, category),
        )


def number(value):
    try:
        num = float(value)
        return num if math.isfinite(num) else None
    except (ValueError, TypeError):
        return None


def catalog(db, ids, pending):
    labels = {k: (n, u, g) for k, n, u, g in db.execute("SELECT * FROM labels")}
    current = {}
    for key, ts, v in pending:
        if key not in current or current[key][0] < ts:
            current[key] = (ts, v)
    result = []
    for key in ids:
        name, unit, category = labels.get(
            key, (key[7:].replace("_", " "), "", group(key, None))
        )
        row = db.execute(
            "SELECT ts,value FROM samples WHERE entity=? ORDER BY ts DESC LIMIT 1",
            (key,),
        ).fetchone()
        if key in current and (not row or row[0] < current[key][0]):
            row = current[key]
        result.append(
            {
                "id": key,
                "name": name,
                "unit": unit,
                "group": category,
                "ts": row[0] // 1000 if row else None,
                "value": number(row[1]) if row else None,
            }
        )
    return result


def chart(path, entity, hours, end, pending):
    if hours not in RANGES:
        raise ValueError("Invalid range")
    start = end - hours * HOUR
    live = {t: v for k, t, v in pending if k == entity and start <= t <= end}

    def merge(cursor):
        extra = iter(sorted(live.items()))
        item = next(extra, None)
        for t, v in cursor:
            while item and item[0] < t:
                yield item
                item = next(extra, None)
            if item and item[0] == t:
                item = next(extra, None)
            yield t, v
        if item:
            yield item
        yield from extra

    points = []
    count = 0
    lo = hi = None
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        cursor = db.execute(
            "SELECT ts,value FROM samples WHERE entity=? AND ts BETWEEN ? AND ? ORDER BY ts",
            (entity, start, end),
        )
        # Keep extremes, endpoints and an explicit gap per horizontal bucket.
        for _, rows in groupby(
            merge(cursor), lambda r: (r[0] - start) * 400 // (end - start)
        ):
            first = last = low = high = gap = None
            for t, v in rows:
                val = number(v)
                last = (t, val)
                first = first or last
                if val is None:
                    gap = last
                    continue
                count += 1
                if low is None or val < low[1]:
                    low = last
                if high is None or val > high[1]:
                    high = last
            if low:
                lo = low[1] if lo is None else min(lo, low[1])
                hi = high[1] if hi is None else max(hi, high[1])
            points.extend(
                [t // 1000, v]
                for t, v in sorted({first, last, low, high, gap} - {None})
            )
    return {
        "start": start // 1000,
        "end": end // 1000,
        "points": points,
        "count": count,
        "low": lo,
        "high": hi,
    }
