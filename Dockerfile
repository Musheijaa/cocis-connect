FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Production by default; compose.yaml builds with requirements-dev.txt for local work.
COPY requirements.txt requirements-dev.txt ./
ARG REQUIREMENTS=requirements.txt
RUN pip install -r ${REQUIREMENTS}

COPY . .

# Static files are collected into the image, so a deploy never depends on a writable disk.
# The values below exist only for this build step; the real ones come from the host.
RUN DJANGO_SETTINGS_MODULE=config.settings.prod SECRET_KEY=build-only ALLOWED_HOSTS=build \
    python manage.py collectstatic --noinput

RUN useradd --create-home app && mkdir -p /app/media && chown -R app /app
USER app

EXPOSE 8000
# Migrations run before each deploy (railway.json preDeployCommand); this only serves.
CMD ["sh", "scripts/start.sh"]
