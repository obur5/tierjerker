# Tier Jerker · preview

## Local charts in v0.3

Open the app’s Web UI to browse the Pi’s cache. Filter by Energy, Solar, Temperature, Battery or Other and choose a range from one hour to 60 days. Hover, tap or use the arrow keys on the chart to inspect samples. Local CSV reads only the cache. The combined CSV also connects to the configured archives.

The dashboard uses no CDN or remote database requests. It still needs your browser to reach Home Assistant ingress on the local network. It cannot record through a Core outage. A 60-day window only shows data that has been collected or imported. The latest reading can predate a selected window. Statistics describe individual readings, not differences between meter totals. Lines connect reported values. Missing reports may not be detectable.

Choose your own sensor IDs. The app caches names and units locally, infers categories from device class and entity ID, and requests initial history in groups of six. Start with a short import. Persistent storage and import time depend on update rates. No devices are added automatically.

Open the app's Web UI in Home Assistant to see stream status and download a sensor CSV. This app has an independent SQLite cache in /data. It reads the Home Assistant history API and state changes through Supervisor. It never configures Recorder or deletes its rows. The built-in History and Energy panels continue using Recorder.

## Local mode

Before starting, set `sensors` to 1–48 numeric sensor IDs you are comfortable sharing with anyone who has access to the app. It does not apply per-viewer entity permissions. The app subscribes to state changes and saves only selected numeric, unknown or unavailable readings. It stores UTC timestamp, entity ID and value. Attributes, events, statistics, and units are excluded. Identical entity and timestamp pairs keep the first observation.

In local-only mode, the app discards its own cache entries older than local_days on hourly maintenance. Defaults are 60 days local and one day of initial history. Set backfill_days no higher than local_days. Each restart repeats the configured import and each subsequent hourly pass rechecks up to the last day. Zero disables imports. Recorder outages or restarts can leave gaps. Live recording requires Core and its WebSocket to be available.

## Optional NAS mode

Test on a disposable share first. In Settings → System → Storage add a dedicated network share of type Media. The mount must be visible as a distinct mount under /media in the app. The app requests writable media access. Use a dedicated NAS account and share, never the Recorder backup directory. Generate a unique ID with `python3 -c 'import secrets; print(secrets.token_hex(16))'`. Put that 32-character ID alone in a file named .equipment-history at the share root. Set archive_mount to the share's Home Assistant storage name, archive_id to the same ID, and restart. Keep one writer per share. Protect the ID from accidental reuse. It is a volume label, not authentication.

Every hour, the app writes older readings to gzip JSON files, flushes, renames and checks the decompressed digest before committing the local batch index and removing matching local rows. If the mount or marker check fails, archival pauses and local usage may grow. The app expires its own indexed files once the newest reading in a batch is older than expire_days (default 89 days total). This is batch-level expiry, not a strict per-record privacy deadline. A crash during archive expiry or creation may leave an orphan file or stale index. Keep the SQLite index and the share backed up together. Read-back does not prove physical durability on a remote server. Never use the preview as your only copy.

The CSV combines indexed batches and local data. If a required batch cannot be read, the download fails. Append &local=1 to the download URL to request just local rows. CSV generation currently loads the selected history into memory and reads matching files. Keep the sensor list small. No production NAS performance or recovery tests have been performed.

## Installation and testing

Add https://github.com/obur5/tierjerker to the Home Assistant app store repositories, install Tier Jerker, configure the sensors and start it. Boot is manual for this preview. Run `python3 -m unittest -v test_store` in the source folder for temporary-file tests. To stop collecting, stop the app. Removing the app can discard its local index. Existing Recorder data is independent.

## PostgreSQL in v0.2.0

Choose `backend: postgresql` for new batches. `auto` preserves older setups (filesystem if a mount is configured, otherwise a clean local cache). The explicit alternatives are `filesystem` and `local`. Keep a single archive ID per installation. Leave the old media share and marker accessible until all v0.1 batches expire. Each CSV reads the destinations recorded in the local SQLite index. Switching adapters does not migrate old batches. Local-only mode pauses cleanup if indexed archives still exist.

Use a **separate** database and a unique login. Keep Recorder credentials out of this app. In psql, as an administrator, create a login and set its password interactively:

```sql
CREATE ROLE tierjerker LOGIN CONNECTION LIMIT 6;
\password tierjerker
CREATE DATABASE tierjerker;
REVOKE ALL ON DATABASE tierjerker FROM PUBLIC;
GRANT CONNECT ON DATABASE tierjerker TO tierjerker;
\connect tierjerker
\i tierjerker/schema.sql
GRANT USAGE ON SCHEMA tierjerker TO tierjerker;
GRANT SELECT ON tierjerker.archives TO tierjerker;
GRANT SELECT, INSERT, DELETE ON tierjerker.samples TO tierjerker;
```

Run psql from the repository root. Register the 32 lowercase hex characters from archive_id (generate once if new). Replace the placeholder before executing:

```sql
INSERT INTO tierjerker.archives(origin) VALUES ('<your archive_id>');
```

Allow only the app host to connect over TLS. Use one installation per database. Set the password through the app's password field. Protect app backups as credentials. For a private CA, set pg_ca_base64 to the one-line base64 encoding of its public PEM certificate. Never upload a private key.

```yaml
backend: postgresql
pg_hosts: "db1.example.org,db2.example.org"
pg_port: 5432
pg_database: tierjerker
pg_user: tierjerker
```

The client requires TLS with hostname verification. It tries each host on the same port for a read-write session on each operation. Use names or addresses covered by the certificate. The server controls replication. During a connection failure the local cache stays intact and maintenance retries hourly. A write commits before a fresh read verifies the complete batch. The app removes expired batches from their original destination, including PostgreSQL. A database failover with replication loss, missing files or a lost local index can still cause gaps. Back up the database and index together. Do not downgrade v0.2 data to v0.1.

For external queries use `to_timestamp(ts / 1000000.0)` for UTC microseconds and filter by origin and entity. Values are text to preserve original precision and unknown states. Distinct batches may overlap after a reimport. The CSV merges by timestamp, preferring local values.

## Write batching and archive retention (0.2.1)

Set `flush_seconds: 300` to group live readings into one SQLite transaction every five minutes. A full buffer flushes before accepting another reading, and a normal shutdown requests a final flush. CSV includes pending readings. An abrupt stop can lose the unflushed interval, and disk errors may extend that window. Zero keeps immediate commits. Backfill still writes in separate transactions.

Set `keep_archive: true` to skip automatic expiry for filesystem and PostgreSQL archives and include every indexed batch in the combined export. This takes precedence over expire_days. It does not restore past deletions or affect local-only rolling mode or Home Assistant Recorder. Monitor storage and export size. Switching it off resumes expiration on the next maintenance pass. Use **Local only** for a CSV without remote reads during an outage.
