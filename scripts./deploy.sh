#!/usr/bin/env bash
# Push scripts to the ops box. Reads SSH_CONNECTION / SSH_PASSWORD from ../.env
# Usage: ./deploy.sh
set -euo pipefail

cd "$(dirname "$0")/.."
set -a; . ./.env; set +a

TARGET="${SSH_CONNECTION#ssh://}"
PORT="${SSH_PORT:-22}"

echo "deploying to ${TARGET}"
sshpass -p "$SSH_PASSWORD" rsync -az -e "ssh -p ${PORT} -o StrictHostKeyChecking=no" \
  scripts/ "${TARGET}:/opt/ops/scripts/"
sshpass -p "$SSH_PASSWORD" scp -P "${PORT}" cron.example "${TARGET}:/opt/ops/cron.example"
echo "done"
