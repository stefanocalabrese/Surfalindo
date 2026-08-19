#!/usr/bin/env bash
# Render .env from .env.tpl via 1Password. Run at deploy time only —
# never from cron. Cron sources the rendered .env, costing zero reads.
set -euo pipefail

cd "$(dirname "$0")/.."

: "${OP_SERVICE_ACCOUNT_TOKEN:?OP_SERVICE_ACCOUNT_TOKEN not set}"

umask 077
op inject -i .env.tpl -o .env.tmp
mv .env.tmp .env
chmod 600 .env

if grep -q 'op://' .env; then
  echo "ERROR: .env still contains unresolved op:// references" >&2
  rm -f .env
  exit 1
fi

echo "Rendered .env ($(wc -l < .env) lines, mode $(stat -c %a .env))"
