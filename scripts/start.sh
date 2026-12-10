#!/bin/sh
# Production start (Railway). 1) The release step: migrations and the cache table; if it fails
# the container exits, the new version never turns healthy and the previous one keeps serving.
# 2) The 15-minute jobs (email outbox, reminders) in the background; RUN_JOBS=false turns
# them off. 3) gunicorn on the port the host gives.
set -e
if [ "${RUN_RELEASE:-true}" = "true" ]; then
  sh scripts/release.sh
fi
if [ "${RUN_JOBS:-true}" = "true" ]; then
  sh scripts/cron-loop.sh &
fi
exec gunicorn config.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${WEB_CONCURRENCY:-3}" \
  --timeout "${GUNICORN_TIMEOUT:-60}" \
  --access-logfile - \
  --forwarded-allow-ips "*"
