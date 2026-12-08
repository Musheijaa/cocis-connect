#!/bin/sh
# Development entrypoint for the web container: migrate, then run the dev server.
set -e
python manage.py migrate --noinput
python manage.py createcachetable
exec python manage.py runserver 0.0.0.0:8000
