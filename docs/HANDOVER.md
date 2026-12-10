# CoCIS Connect: handover and runbook

This is the runbook for the class that runs the site. It covers:

1. what the site does and who does what
2. the yearly handover checklist
3. running a programme (Career Week, football, elections, other events)
4. deploying and operating the server
5. backups and restore
6. payments, email and storage
7. data protection duties
8. troubleshooting
9. where things live in the code

New developers: start with the README quick start. It should take less than 15 minutes.

---

## 1. Who does what

| Role | Usually held by | How they get it |
|---|---|---|
| Super-admin | Class ICT lead (two people, so one can cover the other) | `is_superuser`, set in the admin by an existing Super-admin |
| Approver | A lecturer or College administrator | Admin → Users → add to the "Approver" group |
| Treasurer | The committee's named treasurer | "Treasurer" group (includes Organiser rights) |
| Organiser | Committee members | "Organiser" group |
| Visitors and students | Everyone else | No account: browse, RSVP, donate. There is no public sign-up; the Super-admin creates accounts in the Django admin |

- Every role change, payment change and event status change is written to the audit log (Admin → Audit logs).
- Only Approvers publish events. Only the Treasurer sets budgets and targets, and records offline payments and sponsorships. Ticket prices are set with the ticketing partner.

## 2. Yearly handover checklist

Do this when the new committee takes over, in this order.

1. **Accounts**
   - [ ] The outgoing Super-admin makes the incoming ICT lead a Super-admin (Admin → Users → tick "Superuser status" and "Staff status").
   - [ ] The incoming lead signs in, then removes Super-admin from the outgoing people.
   - [ ] Remove last year's Organiser, Treasurer and Approver group memberships. Add this year's.
   - [ ] Change every shared password and the server, DNS, email and payment-provider logins. Store them in the committee password manager, never in the repo.
2. **Site settings** (Admin → Site settings)
   - [ ] Contact email and phone, social links, postal address.
   - [ ] Featured series: set it to this year's Career Week once it exists. An elections series can never be featured.
   - [ ] Donation presets and minimum, order hold times, manual-payment instructions (bank or Mobile Money details).
   - [ ] Branding: keep it off until the College confirms the official colours and logo. For the logo, ask the Public Relations Office (pro@admin.mak.ac.ug). To show the badge: Admin → Site settings → Branding → logo, or put the file at `local/brand/badge.png` (git-ignored, never committed) and run `make seed`. The copy used in development (Dec 2026) was cut out of a website screenshot, so it is low resolution (219×195 px): replace it with the official high-resolution file from the Public Relations Office before launch.
   - [ ] College photos: CoCIS's own photos (they show real people, so they are never committed) live in `local/photos/` with a `photos.json` manifest that says where each one goes (slideshow, event cover, series hero, gallery) and can create past events (e.g. The ICT Symposium 2025, whose **date is a placeholder**). Edit alt text, captions and credits there, then run `make seed`. Before launch, get consent from the people pictured, or upload only photos the College has cleared, through Admin → Hero slides, event covers and galleries. In Docker set `LOCAL_PHOTOS_DIR` if the folder is elsewhere.
   - [ ] Home slideshow: Admin → Home page slides. The seeded slides are Makerere photos from Wikimedia Commons (CC BY-SA); replace or add your own event photos (landscape, at least 1600 px wide, under 5 MB, alt text required). Fill in the credit fields for any photo that isn't the committee's own (they appear on the photo and at /photo-credits/). Up to 8 active slides; drag the order numbers to change the sequence.
3. **This year's Career Week**
   - [ ] Admin → Event series → add a series of kind "Career week", slug e.g. `career-week-2028`. Its pages appear at `/career-week-2028/` with no code change.
   - [ ] Organisers create the Fair and Dinner events in that series. An Approver publishes them.
   - [ ] On the series, set "Fair event" and "Dinner event". This drives the Fair and Dinner pages and Up next.
   - [ ] The Treasurer sets the budgets and the sponsorship and contribution targets on the events.
   - [ ] Sponsor tiers: check names, minimums, slots and benefits (Admin → Sponsor tiers). Tiers are data, so editing them is safe.
   - [ ] Agree the ticket types and prices with the ticketing partner. Then, at Manage → Ticketing → the event → Connect, enter their event ID and embed address, and the ticket types that count toward the class contribution ([TICKETING_INTEGRATION.md](TICKETING_INTEGRATION.md)). Check that `TICKETING_EMBED_ORIGINS` and `TICKETING_WEBHOOK_SECRET` are set and that a test sale shows up under Ticket sales.
   - [ ] Award categories and nominees: in the manage area, under the Dinner.
4. **Archive last year**
   - [ ] Upload the remaining photos to last year's events (My events → Gallery). Alt text is required.
   - [ ] Mark the award winners. The series page turns into a recap automatically once all its events are over.
5. **Before going live each year**
   - [ ] Run `make restore-check` on a recent backup.
   - [ ] Test one donation end to end in the payment sandbox, then switch to live keys. Ask the ticketing partner to send a test sale.
   - [ ] Re-read the privacy notice (`/privacy/`) and get it reviewed if anything changed.

## 3. Running each programme

**Any event**
1. An organiser creates it at Manage → My events → New event, then submits it for approval.
2. An Approver publishes it or returns it with a reason. The organiser is emailed each time.
3. After publishing, organisers edit it directly, and each edit is audited.
4. Organisers then use the buttons on their event: Announcements (pin one to put it on the Home page), Attendees (RSVPs and the partner's ticket buyers, with a CSV download) and Gallery.
5. Free events (not paid and not connected to the ticketing partner) get an RSVP form automatically. Reminders go out 48 hours and 3 hours before the start.

**Student Hub**
- Organisers post at Manage → Student Hub → New post. The post is live straight away; untick "Publish now" to keep a draft.
- The Posts page has counts (All, Live, Drafts, Closed, Featured), search, kind and order filters, and per-post View, Edit, Publish/Unpublish, Feature, Duplicate and Remove. Tick several posts to publish, unpublish, feature or remove them together.
- After its deadline a post moves to "Closed" by itself. Feature one post at a time with "Feature at the top".
- Set the group invite link once in Site settings (Student Hub group link) to show "Join the group".

**Football tournament**
- The Super-admin creates the tournament in the admin and names its organisers.
- From then on, the organisers run teams, fixtures, live scores and the gallery from Manage → the tournament.
- Squad limits, the registration deadline and the rules are set per tournament.

**CoCIS Decides (student elections)** is an information page, not a voting system.
1. An organiser creates an event of type "Elections" for polling day. Debates are separate events in the same series.
2. On the event, Election details holds how and where to vote, who can vote, and the positions with candidate names, one per line. Use names from the electoral commission's official list only.
3. After the count, paste the commission's results link into "Official results".
4. The site shuffles candidate names on every page load, shows no sponsors on election pages and never features an election on the Home page.

**Paid events (tickets)**
- The ticketing partner sells the tickets, sends them to buyers and checks guests in at the door. Their module shows on the event page once it is connected under Manage → Ticketing.
- Their sales arrive through a signed webhook. The Treasurer and the event's organisers see them under Ticket sales; see [TICKETING_INTEGRATION.md](TICKETING_INTEGRATION.md).

## 4. Deploying and operating

Any small VPS with Docker works (2 GB RAM is plenty), as does any host for Django plus PostgreSQL 16.

**Server setup**
1. Install Docker and Compose v2. Clone the repo to e.g. `/srv/cocis-events-hub`.
2. Create `.env` from `.env.example` with at least:
   ```
   DJANGO_SETTINGS_MODULE=config.settings.prod
   SECRET_KEY=<64+ random characters>        # python -c "import secrets; print(secrets.token_urlsafe(64))"
   DEBUG=False
   ALLOWED_HOSTS=events.example.org,admin.events.example.org
   CSRF_TRUSTED_ORIGINS=https://events.example.org,https://admin.events.example.org
   SITE_URL=https://events.example.org
   ADMIN_SITE_URL=https://admin.events.example.org   # the committee's admin address
   DATABASE_URL=postgres://cocis:<strong password>@db:5432/cocis
   EMAIL_URL=smtp+tls://<user>:<password>@<host>:587
   DEFAULT_FROM_EMAIL=CoCIS Connect <events@example.org>
   RATELIMIT_IP_META_KEY=HTTP_X_FORWARDED_FOR  # behind a reverse proxy
   ```
   Also change the database password in `compose.yaml` (`POSTGRES_PASSWORD`) to match.
3. Build with the production requirements: `docker build --build-arg REQUIREMENTS=requirements.txt -t cocis-events-hub .`. Run it with your `.env`, the same database, and a persistent `media/` volume (or `USE_S3=True`).
4. Put a reverse proxy in front for HTTPS, e.g. Caddy (`events.example.org { reverse_proxy web:8000 }` gets certificates automatically) or nginx with Let's Encrypt. It must send `X-Forwarded-Proto`.

**Every deploy**
```bash
git pull
docker compose build
docker compose run --rm web python manage.py migrate
docker compose run --rm web python manage.py createcachetable
docker compose run --rm web python manage.py collectstatic --noinput
docker compose run --rm web python manage.py check --deploy     # must say "no issues"
docker compose up -d
```
Never run `make seed` in production. The command refuses unless `DEBUG` is on.

**Scheduled jobs (every 15 minutes)**
- With Docker: `docker compose --profile cron up -d`.
- On a plain server, use crontab instead:
  ```
  */15 * * * * cd /srv/cocis-events-hub && docker compose exec -T web python manage.py send_outbox
  */15 * * * * cd /srv/cocis-events-hub && docker compose exec -T web python manage.py send_reminders
  ```
- Both are safe to run repeatedly. Reminders are never sent twice, and the outbox retries failed emails with backoff.

**HSTS preload**
- Production sends HSTS for one year, but does not set preload.
- Once the final domain is certain, set `SECURE_HSTS_PRELOAD = True` in `config/settings/prod.py` and remove the `security.W021` silence. Preload is hard to undo.

## 5. Backups and restore

- `docker compose --profile backup up -d` writes `backups/cocis-YYYYMMDD-HHMMSS.sql.gz` daily and keeps 14 days.
- **Copy backups off the server** (e.g. a nightly `rclone copy backups remote:cocis-backups`). A backup on the same disk doesn't survive losing the disk. Media files (photos, logos) need the same treatment unless they're on S3.
- Back up by hand at any time with `make backup`.

**Check a backup** (monthly, and before each handover). This restores into a throwaway database and prints row counts. Live data is not touched.
```bash
make restore-check FILE=backups/cocis-20270318-020000.sql.gz
```

**Restore for real**
```bash
docker compose stop web cron
make backup                                   # safety copy of the current state
make restore FILE=backups/cocis-20270318-020000.sql.gz
docker compose up -d
```
The restore was last tested on 8 Dec 2026: the counts in the throwaway database matched the live one.

## 6. Payments, email and storage

**Payments**
- These settings are for **donations** only. Tickets are paid through the ticketing partner.
- `PAYMENT_PROVIDER=manual` (the default): donations wait with the manual-payment instructions. The Treasurer records each one under Donations, which emails the receipt. Sponsorships are always invoiced and recorded offline.
- `PAYMENT_PROVIDER=flutterwave`: set `FLW_SECRET_KEY`, `FLW_PUBLIC_KEY` and `FLW_WEBHOOK_HASH`. In the Flutterwave dashboard:
  - set the webhook URL to `https://<domain>/payments/webhook/flutterwave/`
  - set the secret hash to the same value as `FLW_WEBHOOK_HASH`
- Test with TEST keys first. A donation counts as paid only after the server verifies the amount and currency with the provider, never on the browser's word.

**Email**
- All email goes through the database outbox (Admin → Email outbox) and is retried up to 6 times.
- If mail stops, check `last_error` there, then the SMTP settings.

**Storage**
- Media is stored on local disk by default.
- For S3-compatible storage, set `USE_S3=True` and the `AWS_*` variables, then copy the existing `media/` folder into the bucket.

## 7. Data protection duties (Uganda DPPA 2019)

- **Retention:** the privacy notice promises to delete or anonymise ticket sale, RSVP and payment records after the financial year plus one year, and enquiries after two years. At each handover, the Super-admin:
  1. runs `docker compose exec web python manage.py purge_personal_data` to see what is due (this changes nothing)
  2. takes a backup with `make backup`
  3. runs the same command with `--apply`

  Payment records keep their amounts and references for the accounts; names, emails, phones, reg numbers, messages and provider payloads are wiped. The run is written to the audit log. The financial year end is the `RETENTION_FY_END_MONTH` setting (default June); confirm it with the Treasurer.
- **Requests:** delete or correct a person's data when they ask, using the admin. Remove photos on request (My events → Gallery → Remove).
- **Exports:** CSV downloads contain personal data and every download is logged. Tell organisers to delete the files after the event.
- **Breaches:** if personal data leaks, tell the College and the Personal Data Protection Office promptly.

## 8. Troubleshooting

| Symptom | Check |
|---|---|
| "Too many attempts" (429) for everyone | Behind a proxy without `RATELIMIT_IP_META_KEY=HTTP_X_FORWARDED_FOR`, all users share one IP |
| Emails not arriving | Admin → Email outbox: `last_error`; is the cron profile running? |
| Donation still pending | Check the webhook URL and hash in the provider dashboard. For manual payments, the Treasurer records it under Donations |
| Ticket sales not showing | Manage → Ticketing shows the last delivery time. Check that the partner's event ID matches, and that `TICKETING_WEBHOOK_SECRET` matches theirs. Replies are explained in TICKETING_INTEGRATION.md |
| Ticket module blank on the event page | Its origin must be in `TICKETING_EMBED_ORIGINS` (the Content-Security-Policy blocks any other) |
| 400 Bad Request after deploy | `ALLOWED_HOSTS` / `CSRF_TRUSTED_ORIGINS` don't match the domain |
| Styles missing in production | `collectstatic` wasn't run |
| Changed templates but layout looks wrong | Run `make css` and commit `core/static/css/app.css` |

## 9. Where things live

- `core/`: site settings, permissions (`require`), the audit log, the email outbox, page views, search, CSV helper, branding, base templates
- `events/`: events, the approval flow, RSVP, reminders, attendees and exports
- `programme/`: Career Week pages, Fair projects, pitching, awards
- `sponsors/`: tiers, sponsorships, logo placement, exhibitors, enquiries
- `ticketing/`: the ticketing partner (embed slot, sales webhook, events feed, Ticket sales pages)
- `payments/`: providers, webhooks, donations, offline payments, the Treasurer area
- `tickets/`: retired; kept only for its migrations
- `football/`: tournaments, fixtures, scores, table, bracket
- `elections/`: the elections information on event pages
- `archive/`: galleries, `/archive/`, impact reports
- **Look and feel:** the design system (fonts, type scale, colours, widths, hero band, article list) is a block of `--ds-*` CSS variables at the top of `core/static/src/input.css`; change a value there and run `make css`. Fonts (Fraunces, Outfit) are self-hosted in `core/static/fonts/`. The Django admin's matching styles are in `templates/admin/base_site.html`. Page titles sit in the green band through `{% block page_hero %}`.

Every decision taken during the build, with its reason, is in `docs/PLAN.md` §8. Before changing behaviour, check there whether it was a deliberate choice.
