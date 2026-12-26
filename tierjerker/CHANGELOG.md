## 0.3.0

- Explore local sensor history on a responsive dashboard with range selection, category filters and keyboard inspection.
- Support up to 48 selected sensors and cache their labels and units locally.
- Combine pending and persisted points, preserve peaks when reducing chart data, and keep both CSV export modes.

## 0.2.1

- Optional live write batching and indefinite archive retention.
- Local-only CSV links and buffered readings in exports.

## 0.2.0

- Add PostgreSQL with mandatory verified TLS and writable-host selection.
- Route reads and expiration by batch, including v0.1 filesystem batches.
- Verify committed rows before retirement and preserve local data on failure.
- Keep the existing 89-day maximum and independent history model.

## 0.1.0

- Initial local cache, filesystem archive and CSV export.
