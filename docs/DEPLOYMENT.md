# Deployment: GitHub → CI/CD → Railway

How the live site is built, checked and deployed, and how to look after it.

## The pipeline

Every push and pull request runs `.github/workflows/ci.yml`:

| Job | What it proves |
|---|---|
| **Lint** | `ruff` and `black` are clean |
| **Tests** | The full test suite passes on PostgreSQL 16, migrations are up to date, and production settings pass `manage.py check --deploy` |
| **Production image** | The `Dockerfile` builds exactly as Railway builds it, then the image is started like production (migrations, health check, home page over HTTPS) |
| **Deploy to Railway** | Only for pushes to `main`, and only if all three jobs above passed. Uploads the code to Railway, which builds it; the new version runs the migrations and takes over once `/healthz/` answers, then checks the live `/healthz/` |

Nothing reaches the live site without passing every check. A failed deploy leaves the previous version running. Pull requests are checked but never deployed. Dependabot opens weekly pull requests for package, Actions and Docker updates, and each one goes through the same checks.

## What runs on Railway

One project with two services:

- **web**: built from the `Dockerfile` using `railway.json`.
  - Each new version first runs `scripts/release.sh` (`migrate`, `createcachetable`) from `scripts/start.sh`; if that fails it never turns healthy and the old version keeps serving. (Not Railway's pre-deploy command: `railway.json` is "config as code", which Railway is retiring on 2027-01-01. The site doesn't depend on it; without it, set the health check path `/healthz/` in the service settings.)
  - It serves with gunicorn and is health-checked at `/healthz/`, which also checks the database.
  - It runs the 15-minute jobs (email outbox, reminders) in the background; `RUN_JOBS=false` turns that off.
  - Uploads live on a **volume** mounted at `/app/media`.
- **Postgres**: Railway's PostgreSQL. The web service reaches it through `DATABASE_URL`.

Static files (CSS, fonts, scripts) are collected into the image at build time and served by WhiteNoise.

### Variables on the web service

| Variable | Value | Why |
|---|---|---|
| `DJANGO_SETTINGS_MODULE` | `config.settings.prod` | Production settings |
| `SECRET_KEY` | a long random string (generate once, never share) | Signs sessions and links |
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` | Railway fills it in |
| `EMAIL_ENABLED` | `false` until email is set up | Mail waits in the outbox; nothing is lost |
| `RAILWAY_RUN_UID` | `0` | Lets the app write to the volume |
| `WEB_CONCURRENCY` | `2` | gunicorn workers; raise with a larger plan |

You don't need to set `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` or `SITE_URL` on Railway: they come from the service's public domain (`RAILWAY_PUBLIC_DOMAIN`). Set them yourself only when you add your own domain (below).

Later, when email is chosen, add `EMAIL_URL` (for example `smtp+tls://user:password@smtp.example.org:587`) and `DEFAULT_FROM_EMAIL`, then set `EMAIL_ENABLED=true`. Mail that waited in the outbox goes out on the next run.

### GitHub settings the pipeline reads

- **Secret** `RAILWAY_TOKEN`: a Railway *project token* for the production environment (Railway → project → Settings → Tokens). Until it is set, the deploy job does nothing and says so.
- **Variable** `PRODUCTION_URL`: for example `https://cocis-connect.up.railway.app`. Used for the after-deploy health check and the link on the GitHub "production" environment.
- **Variable** `RAILWAY_SERVICE` (optional): the web service's name if it isn't `web`.

## First launch (once)

1. **Create the Super-admin** on the live database:
   `railway ssh --service web` then `python manage.py createsuperuser`.
2. **Load the site's written copy** (About, write-ups, FAQs, notices): `python manage.py load_site_copy`.
   - Run it once.
   - It overwrites the About text and the series and event write-ups, so don't re-run it after the committee has edited them.
3. **Add the Treasurer and other committee members** from Manage → People → Add a person.
   - With email off, invitations wait in the outbox.
   - Instead, set their password at People → the person → "Set a new password", and give it to them in person.
4. **Upload the photos** from Manage → Site images: home slideshow, About and Student Hub banners, news photos, event covers, flyers.
   - The real photos are never in git.
5. Never run `make seed` (sample data) on the live site.

## Everyday care

- **Deploy:** merge or push to `main`. Watch the run under GitHub → Actions.
- **Roll back:** in Railway → web → Deployments, choose the last good deployment and click "Redeploy". Or revert the commit on `main`; the pipeline deploys the revert.
- **Logs:** Railway → web → Logs.
  - Failed sign-ins appear as `Sign-in failed for <email>: <reason>`, never with the password.
  - With email off, the 15-minute job logs `Email is switched off … N waiting`.
- **Backups:**
  - Turn on Railway's scheduled backups for the Postgres service (Postgres → Backups; available on paid plans).
  - Also download a manual copy before every big change: `railway connect Postgres`, then `pg_dump`. Or use `pg_dump "$DATABASE_PUBLIC_URL" > backup.sql` from your computer.
  - The uploads volume can be backed up from Railway → web → Volume → Backups.
- **Restore:** the steps in docs/HANDOVER.md ("Restore a backup") work against the Railway database's public URL.

## Your own domain (later)

1. Railway → web → Settings → Networking → Custom domain. Add, for example, `events.cocis.mak.ac.ug`, and create the CNAME record Railway shows.
2. Add these variables:
   - `ALLOWED_HOSTS=events.cocis.mak.ac.ug`
   - `CSRF_TRUSTED_ORIGINS=https://events.cocis.mak.ac.ug`
   - `SITE_URL=https://events.cocis.mak.ac.ug`
3. Update the GitHub variable `PRODUCTION_URL`.
