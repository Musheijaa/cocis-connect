# Deployment: GitHub → CI/CD → Railway

How the live site is built, checked and deployed, and how to look after it.

## The pipeline

Every push and pull request runs `.github/workflows/ci.yml`:

| Job | What it proves |
|---|---|
| **Lint** | `ruff` and `black` are clean |
| **Tests** | The full test suite passes on PostgreSQL 16, migrations are up to date, and production settings pass `manage.py check --deploy` |
| **Production image** | The `Dockerfile` builds exactly as Railway builds it, then the image is started like production (migrations, health check, home page over HTTPS) |
| **Deploy (on Railway's side)** | Railway is connected to the GitHub repository with **Wait for CI** on: for a push to `main` it waits until the three jobs above pass, then builds the same Dockerfile. The new version runs the migrations and takes over once `/healthz/` answers. If any check fails, nothing is deployed |

Nothing reaches the live site without passing every check. A failed deploy leaves the previous version running. Pull requests are checked but never deployed. Dependabot opens weekly pull requests for package, Actions and Docker updates, and each one goes through the same checks.

## What runs on Railway

One project with two services:

- **web**: deployed from the GitHub repository (branch `main`, Wait for CI on) and built from the `Dockerfile`. Those settings, the health check `/healthz/` (300 s) and the restart policy (on failure, 5 retries) are stored in the service's own settings. `railway.json` repeats them, and nothing depends on it once Railway retires it.
  - Each new version first runs `scripts/release.sh` (`migrate`, `createcachetable`) from `scripts/start.sh`; if that fails it never turns healthy and the old version keeps serving. (Not Railway's pre-deploy command, which lived in `railway.json`, the "config as code" file Railway retires on 2027-01-01.)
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

### Connection between GitHub and Railway

Railway → web → Settings → Source: repository `Musheijaa/cocis-connect`, branch `main`, **Wait for CI** on. No token or GitHub secret is needed. To deploy by hand from a computer (for example while GitHub is down): `railway up --service web`.

## First launch (once)

1. **Create the Super-admin** on the live database:
   `railway ssh --service web` then `python manage.py createsuperuser`.
2. **Load the site's written copy** (About, write-ups, FAQs, notices): `python manage.py load_site_copy`.
   - Run it once.
   - It overwrites the About text and the series and event write-ups, so don't re-run it after the committee has edited them.
3. **Add the committee members** (Organisers, Approvers) from Manage → People → Add a person.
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

## Your own domain, and a separate address for the admin

The site can run on two addresses from the same Railway service: the public site (for example `cocisconnect.com`) and the admin side (for example `admin.cocisconnect.com`).
- `/manage/` and `/admin/` open only on the admin address, and public pages redirect back to the public one.
- Signing in on either hands over to the admin automatically.
- Photos, data and settings stay in one place.

Railway's free `…up.railway.app` address is limited to one per service, so the admin address needs a domain of your own (or a College subdomain).

1. In Railway, open web → Settings → Networking → Custom domain. Add both names, for example `cocisconnect.com` and `admin.cocisconnect.com`.
2. At the domain registrar, create the DNS records Railway shows for each name. Wait until Railway marks both as active; it issues the HTTPS certificates itself.
3. Add two variables to the web service:
   - `SITE_URL=https://cocisconnect.com`
   - `ADMIN_SITE_URL=https://admin.cocisconnect.com`

   Both hosts are trusted automatically (allowed hosts and forms); nothing else is needed. The service redeploys by itself.
4. Check the addresses:
   - `https://cocisconnect.com/manage/` should redirect to the admin address.
   - Signing in at `https://cocisconnect.com/accounts/login/` should land on the admin dashboard.
5. Send the partner the new webhook address (`https://cocisconnect.com/api/ticketing/webhook/`).

For a public address only, without a separate admin, do steps 1–3 with just `SITE_URL`.
