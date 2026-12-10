#!/bin/sh
# Production start (Railway): the 15-minute jobs (email outbox, reminders) run in the
# background, and gunicorn serves the site on the port the host gives. Set RUN_JOBS=false
# to run the jobs somewhere else instead.
if [ "${RUN_JOBS:-true}" = "true" ]; then
  sh scripts/cron-loop.sh &
fi
exec gunicorn config.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${WEB_CONCURRENCY:-3}" \
  --timeout "${GUNICORN_TIMEOUT:-60}" \
  --access-logfile - \
  --forwarded-allow-ips "*"
