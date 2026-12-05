# ops-scripts

Small collection of ops helpers for the reporting stack.

## Scripts

- `scripts/snapshot_sync.py` - nightly pg_dump of the reporting DB, uploaded to S3 with retention pruning
- `scripts/restore_check.sh` - verifies the latest snapshot landed in the bucket
- `scripts/deploy.sh` - rsyncs scripts to the ops box (reads `.env`)

## Setup

```
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

Needs `pg_dump` (postgresql-client) and network access to the reporting DB.

## Usage

```
./scripts/snapshot_sync.py --dry-run -v
./scripts/snapshot_sync.py --keep 14
```

Config can be overridden with `SNAPSHOT_*` env vars, e.g. `SNAPSHOT_DB_HOST`.
See `cron.example` for the production schedule.

## Notes

- Vault migration is tracked in OPS-412
- Failures post to #data-ops when a Slack webhook is configured
