# CoCIS Connect

A mobile-first website for student events at the College of Computing and Information Sciences (CoCIS), Makerere University. It covers Career Week 2027 (Career Fair and Finalists' Dinner), the CoCIS Football Tournament, CoCIS Decides (student elections) and every committee event.

Built with Django 5, PostgreSQL 16, Django templates, HTMX and Tailwind CSS.

> **Status:** all nine milestones are built. [docs/GAPS.md](docs/GAPS.md) lists each requirement and anything not done. [docs/HANDOVER.md](docs/HANDOVER.md) is the runbook for the committee and next year's class. [docs/PLAN.md](docs/PLAN.md) records the plan and every decision, and [CLAUDE.md](CLAUDE.md) is the original spec.

## Quick start (Docker, about 5 minutes)

Requirements: Docker with Compose v2, and `make`.

```bash
cp .env.example .env    # make dev does this for you if .env is missing
make dev                # builds and starts web + db → http://localhost:8000
make seed               # in a second terminal: sample data + one user per role
```

Sign in at http://localhost:8000/accounts/login/ with a seed user (password `changeme`, development only). Committee members land on their dashboard at `/manage/`. Change your password from the dashboard header.

| Email | Role |
|---|---|
| superadmin@example.com | Super-admin (everything, including the Django admin at `/admin/`) |
| treasurer@example.com | Treasurer (also an organiser: owns the sample events) |

Other roles (Organiser, Approver, Election Officer, students) are given to real people: create the account, then add it to a group in the Django admin.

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
| `make restore-check FILE=…` | Prove a backup restores, using a throwaway database |
| `make help` | List every target |

### Without Docker for the app (faster tests)

```bash
make venv          # creates .venv with dev dependencies (Python 3.12)
make up-db         # PostgreSQL only, on localhost:5434
make test-local    # pytest against that database
.venv/bin/python manage.py runserver
```

Tests use PostgreSQL rather than SQLite, because the money code's row locking (`select_for_update`) must be tested against a real database.

## Environment variables

Every variable is listed in [.env.example](.env.example). The important ones:

| Variable | Default | Notes |
|---|---|---|
| `SECRET_KEY` | dev value | **Required in production.** Long and random |
| `DEBUG` | `True` in dev | Always `False` in production |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated |
| `CSRF_TRUSTED_ORIGINS` | – | Production, e.g. `https://events.example.org` |
| `SITE_URL` | `http://localhost:8000` | Used in emails and share links |
| `ADMIN_SITE_URL` | empty (admin at `SITE_URL/manage/`) | Optional, for production: the admin's own address; its host must be in `ALLOWED_HOSTS`. `/manage/` and `/admin/` on the public address redirect there; signing in on the public site carries over by a one-time link. Leave empty when developing |
| `DATABASE_URL` | `postgres://cocis:cocis@localhost:5434/cocis` | Compose points the web container at `db` |
| `DB_HOST_PORT` | `5434` | Host port for the compose database |
| `EMAIL_URL` | `consolemail://` | Production: `smtp+tls://user:pass@host:587` |
| `DEFAULT_FROM_EMAIL` | `CoCIS Connect <no-reply@localhost>` | |
| `USE_S3` and `AWS_*` | `False` | S3-compatible media storage |
| `PAYMENT_PROVIDER` | `manual` | `manual` (Treasurer confirms) or `flutterwave` (MoMo MTN/Airtel + card) |
| `FLW_BASE_URL` | `https://api.flutterwave.com` | Flutterwave API base; sandbox uses TEST keys |
| `FLW_SECRET_KEY` | | Flutterwave secret key (server only) |
| `FLW_WEBHOOK_HASH` | | Secret hash set in the Flutterwave dashboard; checked on every webhook |
| `RATELIMIT_IP_META_KEY` | – | Set to `HTTP_X_FORWARDED_FOR` behind a reverse proxy |
| `RETENTION_FY_END_MONTH` | `6` | Month the committee's financial year ends, for `purge_personal_data` |

Settings that the committee changes without a deploy live in the database, under **Site settings** in the admin. They include the site name, contact email and phone, postal address, social links, the branding switch with College colours (`#RRGGBB`, checked for readable contrast) and logo, progress-bar switches, donation presets and minimum, order hold times and manual-payment instructions.

## Roles

Roles are Django groups, which the Super-admin assigns under People and roles. Every role change is written to the audit log.

| Role | Can |
|---|---|
| Visitor (no login) | Browse, donate, RSVP to free events, send sponsor enquiries; buy tickets through the ticketing partner's module on event pages |
| Student (any signed-in user) | Also submit a Fair project, register a football team as captain |
| Organiser | Student Hub posts; own events (including elections pages), announcements, galleries, attendees (RSVPs and the partner's ticket buyers), ticket sales, CSV exports; football tournaments they are named on |
| Treasurer | Organiser rights, plus donations, sponsorships, offline payments and exports; ticket sales and the class contribution from the ticketing partner; connecting the partner's module (see the Treasurer guide below) |
| Approver | Publish or reject submitted events; impact reports |
| Super-admin (`is_superuser`) | All event content and approvals; **People and roles** (`/manage/people/`: give or remove roles, lock accounts, invite someone by email), **Activity log** (`/manage/activity/`), **Emails not sent** (`/manage/emails/`, retry); second approval of large payments; **Ticketing** (connect the partner's module to an event); tiers and site settings in the Django admin |

Every view under `/manage/` must use `core.permissions.require(...)`, and a test fails if one doesn't.

## Treasurer guide

The Treasurer's pages are under **Finance** in the admin menu (`/manage/finance/<series>/`). They work on a phone (360 px). Screenshots use fictional sample data.

![Finance dashboard](docs/img/treasurer/dashboard.png)

**Tickets are sold by Custospark Events**, not by this site (December 2026; see
[docs/TICKETING_INTEGRATION.md](docs/TICKETING_INTEGRATION.md)). The ticket buttons open their
event page. Their orders are pulled from their API every 15 minutes, instalment buyers are
recorded by the Treasurer, and the Treasurer sees all of it under
**Ticket sales**: received, still owed, seats, and the class contribution against its target, with a
CSV. The partner handles ticket payments, reminders to buyers and the door.

**Dashboard.** Money recorded here (online donations and offline payments), donations, sponsorship by tier against the target, and, shown on their own, the ticket money and class contribution reported by the partner. Pick another series at the top. Exports at the bottom give CSVs in whole UGX with EAT times; their totals match the dashboard.

**Payments.** Every donation and offline payment, with filters (dates, method, status) and a search box (name, phone, email, reference). Any counted offline payment can be **reversed** here: give a reason. Nothing is ever deleted; a reversal is a second, negative entry.

![Payments list](docs/img/treasurer/payments.png)

**Record payment.** Cash, bank or Mobile Money you received by hand, for a donation or a sponsorship. It counts exactly like an online payment: the donation receipt and the sponsorship status update. Rules:
- never more than what is owed;
- not dated in the future;
- above **UGX 500,000** (Site settings → second approval threshold) it waits for a second person: another Treasurer or the Super-admin, never the person who recorded it. Until then it does not count.

![Record a payment](docs/img/treasurer/record.png)

**Second approvals.** Large payments waiting for a second person. The badge in the menu counts them.

![Second approvals](docs/img/treasurer/approvals.png)

**Daily summary.** Every morning from 07:00 EAT each Treasurer gets an email with yesterday's money in, by method.

The Treasurer cannot publish or approve events, change roles or settings, or touch election results. Every money action is in the audit log.

<img src="docs/img/treasurer/phone-dashboard.png" alt="Finance dashboard on a phone" width="240">

## Scheduled jobs

`send_outbox` (email retries), `send_reminders` (48 h and 3 h reminders to RSVPs, never sent twice; the Treasurers' daily summary from 07:00 EAT) run every 15 minutes. With Docker, start them with `docker compose --profile cron up -d`. On Railway they will run as a separate cron service (set up in the deployment step).

## Backups

`docker compose --profile backup up -d` writes a daily compressed dump to `./backups` and keeps 14 days. Copy the dumps off the server too (see HANDOVER.md).

- Check a backup without touching live data: `make restore-check FILE=backups/cocis-YYYYMMDD-HHMMSS.sql.gz`.
- Restore over the live database: `make restore FILE=…`. Stop the web container first, and take a fresh backup before you do.

## Deployment (summary; the full runbook is in [docs/HANDOVER.md](docs/HANDOVER.md))

The live site runs on **Railway**, deployed by GitHub Actions after every check passes. See **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)** for the pipeline, the Railway services and variables, first launch, rollbacks and backups. The steps below are for any other server.

1. Set `DJANGO_SETTINGS_MODULE=config.settings.prod`, plus `SECRET_KEY`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `DATABASE_URL`, `EMAIL_URL`, `SITE_URL` and `ADMIN_SITE_URL` (point both hosts' DNS at the server).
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
events/     … plus RSVP, reminders, attendees and CSV exports
programme/  Career Week: series pages, Up next, Fair projects and pitching, Dinner awards, recap
sponsors/   tiers (data), sponsors, sponsorships, logo placement, exhibitors, enquiries, /manage/sponsors
hub/        Student Hub: opportunities and resources for students, /manage/hub/
ticketing/  the ticketing partner: embed slot, signed sales webhook, events feed, Ticket sales pages
tickets/    retired (Dec 2026): kept only for the migrations that drop its tables
payments/   payment providers (manual, Flutterwave), webhooks, donations, offline payments, Treasurer area
football/   tournaments, teams and squads, fixtures, live scores, league table, bracket, stats
elections/  CoCIS Decides: voting details, positions and candidate names on an elections event
archive/    galleries, /archive/, impact reports
docs/       PLAN.md, HANDOVER.md, GAPS.md
scripts/    container entrypoints, cron and backup loops
```
