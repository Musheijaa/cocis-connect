#!/bin/sh
# Runs at the start of each new version (scripts/start.sh), before it serves. If it fails, the
# new version never turns healthy and the previous one keeps serving.
set -e
python manage.py migrate --noinput
python manage.py createcachetable
echo "Release step done."
