FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt requirements-dev.txt ./
ARG REQUIREMENTS=requirements-dev.txt
RUN pip install -r ${REQUIREMENTS}

COPY . .

RUN useradd --create-home app && mkdir -p /app/staticfiles /app/media && chown -R app /app
USER app

EXPOSE 8000
# Production: run collectstatic and migrate on deploy, then serve with gunicorn.
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3"]
