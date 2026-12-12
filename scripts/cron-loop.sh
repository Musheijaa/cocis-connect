#!/bin/sh
# Runs the scheduled management commands every 15 minutes (email outbox, reminders, ticket
# sales from Custospark). Each command is idempotent.
# Used by `docker compose --profile cron` locally and by scripts/start.sh in production.
# On a plain server, use crontab instead (see docs/HANDOVER.md).
while true; do
  python manage.py send_outbox || true
  for cmd in send_reminders sync_ticketing; do
    if python manage.py help "$cmd" >/dev/null 2>&1; then
      python manage.py "$cmd" || true
    fi
  done
  sleep 900
done
