# Local Recorder roadmap

Keep Home Assistant's native History panel usable when an external archive is offline. Tier Jerker should be optional. The existing app stores its own selected sensor samples and does not manage Recorder tables.

## Before enabling a local deployment

- [ ] Document a local PostgreSQL + TimescaleDB setup, including authentication, SSD write monitoring, capacity alerts and tested backup recovery.
- [ ] Add an explicit pause control for archival that preserves the existing batch index and never deletes cached rows because a destination is offline.
- [ ] Provide an export and import command for existing PostgreSQL batches. Verify digests, timestamps and origin before changing routes. Keep the source until a restore test passes.
- [ ] Make local charts and CSV independent of remote storage. Test after a restart with all remote hosts unreachable, including Supervisor ingress and authorization.
- [ ] Display the oldest local reading, missing intervals and the last verified archive write per sensor.
- [ ] Benchmark bounded-memory CSV exports and multi-million-point queries on ARM64.

## Before any native Recorder tiering

- [ ] Discuss a supported read and retirement contract with Home Assistant maintainers. Keep database schema changes out of the add-on.
- [ ] Test late state updates, shared attributes, purges, migration, backup restoration and failover against disposable fixtures.
- [ ] Require explicit retention settings and a recoverable copy before any destructive migration.
