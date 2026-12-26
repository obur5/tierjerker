# Tier Jerker · preview

Open the app's Web UI in Home Assistant to see stream status and download a sensor CSV. This app has an independent SQLite cache in /data. It reads the Home Assistant history API and state changes through Supervisor. It never configures Recorder or deletes its rows. The built-in History and Energy panels continue using Recorder.

## Local mode

Before starting, set `sensors` to 1–12 numeric sensor IDs you are comfortable sharing with anyone who has access to the app. It does not apply per-viewer entity permissions. The app subscribes to state changes and saves only selected numeric, unknown or unavailable readings. It stores UTC timestamp, entity ID and value. Attributes, events, statistics, and units are excluded. Identical entity and timestamp pairs keep the first observation.

With archive_mount blank, the app discards its own cache entries older than local_days on hourly maintenance. Defaults are 60 days local and one day of initial history. Set backfill_days no higher than local_days. Each restart repeats the configured import and each subsequent hourly pass rechecks up to the last day. Zero disables imports. Recorder outages or restarts can leave gaps. Live recording requires Core and its WebSocket to be available.

## Optional NAS mode

Test on a disposable share first. In Settings → System → Storage add a dedicated network share of type Media. The mount must be visible as a distinct mount under /media in the app. The app requests writable media access. Use a dedicated NAS account and share, never the Recorder backup directory. Generate a unique ID with `python3 -c 'import secrets; print(secrets.token_hex(16))'`. Put that 32-character ID alone in a file named .equipment-history at the share root. Set archive_mount to the share's Home Assistant storage name, archive_id to the same ID, and restart. Keep one writer per share. Protect the ID from accidental reuse. It is a volume label, not authentication.

Every hour, the app writes older readings to gzip JSON files, flushes, renames and checks the decompressed digest before committing the local batch index and removing matching local rows. If the mount or marker check fails, archival pauses and local usage may grow. The app expires its own indexed files once the newest reading in a batch is older than expire_days (default 89 days total). This is batch-level expiry, not a strict per-record privacy deadline. A crash during archive expiry or creation may leave an orphan file or stale index. Keep the SQLite index and the share backed up together. Read-back does not prove physical durability on a remote server. Never use the preview as your only copy.

The CSV combines indexed batches and local data. If a required batch cannot be read, the download fails. Append &local=1 to the download URL to request just local rows. CSV generation currently loads the selected history into memory and reads matching files. Keep the sensor list small. No production NAS performance or recovery tests have been performed.

## Installation and testing

Add https://github.com/obur5/tierjerker to the Home Assistant app store repositories, install Tier Jerker, configure the sensors and start it. Boot is manual for this preview. Run `python3 -m unittest -v test_store` in the source folder for temporary-file tests. To stop collecting, stop the app. Removing the app can discard its local index. Existing Recorder data is independent.
