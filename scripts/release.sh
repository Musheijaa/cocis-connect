#!/bin/sh
# Runs once before each deploy goes live (railway.json preDeployCommand). If it fails, the
# new version is not switched on and the previous one keeps serving.
set -e
python manage.py migrate --noinput
python manage.py createcachetable
echo "Release step done."
