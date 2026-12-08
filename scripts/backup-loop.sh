#!/bin/sh
# Daily compressed pg_dump into /backups. Dumps older than KEEP_DAYS are pruned.
set -e
while true; do
  file="/backups/cocis-$(date +%Y%m%d-%H%M%S).sql.gz"
  pg_dump --no-owner --clean --if-exists | gzip > "$file"
  echo "Backup written: $file"
  find /backups -name 'cocis-*.sql.gz' -mtime +"${KEEP_DAYS:-14}" -delete
  sleep 86400
done
