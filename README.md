# Tier Jerker

## Local charts in v0.3

Open the app’s Web UI to browse the Pi’s cache. Filter by Energy, Solar, Temperature, Battery or Other and choose a range from one hour to 60 days. Hover, tap or use the arrow keys on the chart to inspect samples. Local CSV reads only the cache. The combined CSV also connects to the configured archives.

The dashboard uses no CDN or remote database requests. It still needs your browser to reach Home Assistant ingress on the local network. It cannot record through a Core outage. A 60-day window only shows data that has been collected or imported. The latest reading can predate a selected window. Statistics describe individual readings, not differences between meter totals. Lines connect reported values. Missing reports may not be detectable.

Choose your own sensor IDs. The app caches names and units locally, infers categories from device class and entity ID, and requests initial history in groups of six. Start with a short import. Persistent storage and import time depend on update rates. No devices are added automatically.

**An overcomplicated way to remember how hot your router was last Tuesday.**

Tier Jerker is an experimental Home Assistant OS app (add-on) for numeric sensor history. Keep recent readings in SQLite, send older batches to PostgreSQL or a dedicated filesystem share, and explore local readings on an interactive chart or download both tiers as one CSV.

> **Preview** · This app keeps a separate copy. It does not move or purge Home Assistant Recorder data, reduce Recorder storage, or change the built-in History panel. Keep your existing backups.

## Install

[Add this repository to Home Assistant](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fobur5%2Ftierjerker) or add `https://github.com/obur5/tierjerker` manually under **Settings → Apps → App store → ⋮ → Repositories**.

1. Install **Tier Jerker (preview)** on an aarch64 or amd64 host.
2. In Configuration, choose 1–48 numeric sensors from your own instance. Start small.
3. Start the app and open its Web UI. Select a sensor to download its CSV.

Example configuration, with archiving off:

```yaml
sensors:
  - sensor.router_cpu_temperature
local_days: 60
backfill_days: 1
archive_mount: ""
archive_id: ""
expire_days: 89
```

## Where do the readings go?

| Mode | Recent readings | Older readings |
| --- | --- | --- |
| Local only (default) | SQLite in the app data directory | Removed from this cache after 60 days |
| PostgreSQL | Same local cache | Queryable rows in a separate database, verified before local removal |
| Filesystem enabled | Same local cache | Verified gzip batches on the share, expiring after 89 days total by default |
| Archive unavailable | Collection continues while Core and disk space are available | Offload pauses. Local-only CSV is still available |

The app requests Home Assistant API access and writable media access. Anyone with access to its Web UI can export the configured sensors. Choose non-sensitive telemetry. Read the [adapter setup and limitations](https://github.com/obur5/tierjerker/blob/main/tierjerker/DOCS.md) before enabling archival. Real NAS recovery and large exports still need testing.

## Development

Run the storage tests with Python 3.11 or newer. They use temporary files and need no Home Assistant instance.

```sh
python3 -m unittest discover -s tierjerker -v
```

The app uses Supervisor's WebSocket and history APIs. It writes batches as PostgreSQL rows or gzip files, verifies their SHA-256 digest, and commits the batch index and local row removal together in SQLite. The local index is required to read the archive. This is an independent community project.

PostgreSQL integration tests require a disposable database prepared with [schema.sql](https://github.com/obur5/tierjerker/blob/main/tierjerker/schema.sql), Psycopg 3 and TEST_PG_DSN. See the GitHub Actions workflow.

### Optional settings in v0.2.1

Use `flush_seconds: 300` for five-minute live write batches and `keep_archive: true` to disable automatic archive expiry. Sudden power loss can drop buffered readings. The **Local only** CSV link works without reaching the archive. Both options are opt-in.
