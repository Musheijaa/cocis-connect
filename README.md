# CoCIS Events Hub

A mobile-first website for student events at the College of Computing and Information Sciences (CoCIS), Makerere University. It covers Career Week 2027 (Career Fair and Finalists' Dinner), the CoCIS Football Tournament, CoCIS Decides (student elections) and every committee event.

Built with Django 5, PostgreSQL 16, Django templates, HTMX and Tailwind CSS.

> **Status:** Milestones 1–4 (Foundation, Events, Career Week, Sponsors) are done. See [docs/PLAN.md](docs/PLAN.md) for the plan and the decisions behind it, and [CLAUDE.md](CLAUDE.md) for the full spec.

## Quick start (Docker, about 5 minutes)

Requirements: Docker with Compose v2, and `make`.

```bash
cp .env.example .env    # make dev does this for you if .env is missing
make dev                # builds and starts web + db → http://localhost:8000
make seed               # in a second terminal: sample data + one user per role
```

Sign in at http://localhost:8000/accounts/login/ with any seed user. The password is `changeme` (development only).

| Email | Role |
|---|---|
| superadmin@example.com | Super-admin (Django admin at `/admin/`) |
| organiser@example.com, organiser2@example.com | Organiser |
| treasurer@example.com | Treasurer |
| approver@example.com | Approver |
| officer@example.com | Election Officer |
| student@example.com | Student |
| candidate@example.com | Student with the Candidate flag |

## Everyday commands

| Command | What it does |
|---|---|
| `make dev` | Start the site and database |
| `make seed` | Load sample data (idempotent) |
| `make test` | Run the test suite in Docker |
| `make lint` / `make fmt` | Check / fix style with ruff and black |
| `make makemigrations` / `make migrate` | Database migrations |
| `make css` / `make css-watch` | Rebuild Tailwind CSS (needs `make venv`); commit `core/static/css/app.css` |
| `make backup` / `make restore FILE=…` | One-off database backup / restore |
| `make help` | List every target |

### Without Docker for the app (faster tests)

```bash
make venv          # creates .venv with dev dependencies (Python 3.12)
make up-db         # PostgreSQL only, on localhost:5434
make test-local    # pytest against that database
.venv/bin/python manage.py runserver
```

Tests use PostgreSQL rather than SQLite, because ticket-stock locking (`select_for_update`) must be tested against a real database.

## Environment variables

Every variable is listed in [.env.example](.env.example). The important ones:

| Variable | Default | Notes |
|---|---|---|
| `SECRET_KEY` | dev value | **Required in production.** Long and random |
| `DEBUG` | `True` in dev | Always `False` in production |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated |
| `CSRF_TRUSTED_ORIGINS` | – | Production, e.g. `https://events.example.org` |
| `SITE_URL` | `http://localhost:8000` | Used in emails and share links |
| `DATABASE_URL` | `postgres://cocis:cocis@localhost:5434/cocis` | Compose points the web container at `db` |
| `DB_HOST_PORT` | `5434` | Host port for the compose database |
| `EMAIL_URL` | `consolemail://` | Production: `smtp+tls://user:pass@host:587` |
| `DEFAULT_FROM_EMAIL` | `CoCIS Events Hub <no-reply@localhost>` | |
| `USE_S3` and `AWS_*` | `False` | S3-compatible media storage |
| `PAYMENT_PROVIDER` | `manual` | `manual` (Treasurer confirms) or `flutterwave` (MoMo MTN/Airtel + card) |
| `FLW_BASE_URL` | `https://api.flutterwave.com` | Flutterwave API base; sandbox uses TEST keys |
| `FLW_SECRET_KEY` | | Flutterwave secret key (server only) |
| `FLW_WEBHOOK_HASH` | | Secret hash set in the Flutterwave dashboard; checked on every webhook |
| `RATELIMIT_IP_META_KEY` | – | Set to `HTTP_X_FORWARDED_FOR` behind a reverse proxy |

Settings that the committee changes without a deploy live in the database, under **Site settings** in the admin. They include the site name, contact email and phone, postal address, social links, the branding switch with College colours (`#RRGGBB`, checked for readable contrast) and logo, progress-bar switches, the election-results switch, donation presets and minimum, order hold times and manual-payment instructions.

## Roles

Roles are Django groups, which the Super-admin assigns in the admin. Every role change is written to the audit log.

| Role | Can |
|---|---|
| Visitor (no login) | Browse, buy tickets, donate, send sponsor enquiries |
| Student (any signed-in user) | Also RSVP, see own tickets, submit a Fair project |
| Organiser | Manage own events, announcements, attendees and check-in |
| Treasurer | Organiser rights, plus all payments, donations and contributions |
| Approver | Publish or reject submitted events |
| Election Officer | Positions, candidates and results for their own election |
| Super-admin (`is_superuser`) | Users, roles, tiers, site settings |

Every view under `/manage/` must use `core.permissions.require(...)`, and a test fails if one doesn't.

## Scheduled jobs

`send_outbox` (email retries) runs every 15 minutes. `send_reminders` and `expire_orders` join it in later milestones. With Docker, start them with `docker compose --profile cron up -d`.

## Backups

`docker compose --profile backup up -d` writes a daily compressed dump to `./backups` and keeps 14 days. To restore: `make restore FILE=backups/cocis-YYYYMMDD-HHMMSS.sql.gz`.

## Deployment (summary; the full runbook comes in docs/HANDOVER.md, milestone 9)

1. Set `DJANGO_SETTINGS_MODULE=config.settings.prod`, plus `SECRET_KEY`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `DATABASE_URL`, `EMAIL_URL` and `SITE_URL`.
2. Build with `docker build --build-arg REQUIREMENTS=requirements.txt .`.
3. On each deploy: `python manage.py migrate && python manage.py createcachetable && python manage.py collectstatic --noinput`.
4. Serve with gunicorn (the image's default command) behind HTTPS.
5. Run `python manage.py check --deploy`. It must pass, and CI runs it too.

## Project layout

```
config/     settings (base, dev, test, prod), urls, wsgi
accounts/   User (email login), roles, sign-up, role-change auditing
core/       site settings, audit log, email outbox, permissions, images, sharing, base templates
events/     series, events, programme, announcements, calendar, .ics, approval flow, /manage/events
programme/  Career Week: series pages, Up next, Fair projects and pitching, Dinner awards, recap
sponsors/   tiers (data), sponsors, sponsorships, logo placement, exhibitors, enquiries, /manage/sponsors
docs/       PLAN.md (and later HANDOVER.md, GAPS.md)
scripts/    container entrypoints, cron and backup loops
```
