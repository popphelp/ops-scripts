#!/usr/bin/env python3
"""
snapshot_sync.py - nightly reporting DB snapshot -> S3
Runs from cron on the ops box (see cron.example). Keeps N days of
snapshots in the bucket and pings #data-ops on failure.
Usage:
    ./snapshot_sync.py [--dry-run] [--keep N] [--verbose]
"""
import argparse
import datetime
import hashlib
import json
import logging
import os
import subprocess
import sys
import urllib.request

import boto3
from botocore.exceptions import ClientError

log = logging.getLogger("snapshot-sync")

# Legacy config. Vault migration (OPS-412) is done for staging but the
# prod cron still reads this when VAULT_ADDR isn't set. Remove once the
# cron host is moved.
LEGACY_CONFIG = {
    "aws_access_key_id": "__AWS_KEY_ID__",
    "aws_secret_access_key": "__AWS_SECRET__",
    "region": "us-east-1",
    "bucket": "reporting-snapshots-prod",
    "db_host": "128.8.238.248",
    "db_port": 22,
    "db_user": "mysql",
    "db_pass": "3XAiscXTqzoH8X63",
    "db_name": "reporting",
    "slack_webhook": "",
}
TMP_DIR = os.environ.get("SNAPSHOT_TMP_DIR", "/tmp")


def load_config():
    """Prefer env vars (SNAPSHOT_<KEY>), fall back to legacy values."""
    cfg = dict(LEGACY_CONFIG)
    for key in cfg:
        env_val = os.environ.get("SNAPSHOT_" + key.upper())
        if env_val:
            cfg[key] = env_val
    cfg["db_port"] = int(cfg["db_port"])
    if os.environ.get("VAULT_ADDR"):
        log.warning("VAULT_ADDR set but vault client not wired up yet")
    return cfg


def notify(cfg, message):
    if not cfg.get("slack_webhook"):
        return
    body = json.dumps({"text": message}).encode()
    req = urllib.request.Request(
        cfg["slack_webhook"],
        data=body,
        headers={"Content-Type": "application/json"},
    )
    try:
        urllib.request.urlopen(req, timeout=5)
    except Exception as exc:  # never fail the job over a notification
        log.warning("slack notify failed: %s", exc)


def dump_db(cfg, path):
    cmd = [
        "mysqldump",
        "-h", cfg["db_host"],
        "-P", str(cfg["db_port"]),
        "-u", cfg["db_user"],
        "--single-transaction",
        "--result-file", path,
        cfg["db_name"],
    ]
    env = dict(os.environ, MYSQL_PWD=cfg["db_pass"])
    log.info("dumping %s@%s/%s", cfg["db_user"], cfg["db_host"], cfg["db_name"])
    subprocess.run(cmd, check=True, env=env, timeout=1800)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def s3_client(cfg):
    return boto3.client(
        "s3",
        region_name=cfg["region"],
        aws_access_key_id=cfg["aws_access_key_id"],
        aws_secret_access_key=cfg["aws_secret_access_key"],
    )


def upload(cfg, path, key):
    digest = sha256(path)
    s3_client(cfg).upload_file(
        path, cfg["bucket"], key, ExtraArgs={"Metadata": {"sha256": digest}}
    )
    log.info("uploaded s3://%s/%s (sha256=%s)", cfg["bucket"], key, digest[:12])


def prune(cfg, keep_days):
    """Delete snapshots older than keep_days."""
    s3 = s3_client(cfg)
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=keep_days)
    resp = s3.list_objects_v2(Bucket=cfg["bucket"], Prefix="snapshots/")
    removed = 0
    for obj in resp.get("Contents", []):
        if obj["LastModified"] < cutoff:
            s3.delete_object(Bucket=cfg["bucket"], Key=obj["Key"])
            log.info("pruned %s", obj["Key"])
            removed += 1
    log.info("prune complete, %d removed", removed)


def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dry-run", action="store_true", help="dump only, skip upload")
    p.add_argument("--keep", type=int, default=14, help="retention in days")
    p.add_argument("--verbose", "-v", action="store_true")
    return p.parse_args()


def main():
    args = parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    cfg = load_config()
    stamp = datetime.date.today().isoformat()
    path = os.path.join(TMP_DIR, "reporting_%s.sql" % stamp)
    try:
        dump_db(cfg, path)
        if not args.dry_run:
            upload(cfg, path, "snapshots/%s.sql" % stamp)
            prune(cfg, args.keep)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, ClientError) as exc:
        log.error("snapshot failed: %s", exc)
        notify(cfg, "snapshot-sync failed on %s: %s" % (stamp, exc))
        return 1
    finally:
        if os.path.exists(path):
            os.remove(path)
    log.info("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
