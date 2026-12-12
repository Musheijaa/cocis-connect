# CoCIS Connect – Build Plan

Status: **approved 2026-12-08** (all §6 defaults accepted).
The full spec is in `CLAUDE.md`. The open questions in §6 must be answered (or their proposed defaults accepted) before the milestones they affect.

---

## 1. Dependencies

Each entry gives a one-line reason, as §11 requires.

| Package | Why |
|---|---|
| Django 5.1, psycopg[binary] 3 | Required stack; psycopg 3 is the current PostgreSQL driver |
| django-environ | Required; reads `.env` |
| django-storages + boto3 | Required; S3-compatible media, switched on by env var |
| Pillow | ImageField, WebP conversion, upload validation |
| qrcode | Required; QR codes for e-tickets |
| reportlab | Ticket PDF attachment; pure Python, so no system libraries (unlike WeasyPrint) |
| django-ratelimit | Rate limits on forms and login (NFR-05); small and widely used |
| httpx | Server-side `verify()` calls to Flutterwave |
| gunicorn, whitenoise | Production web server and static files without a separate nginx in v1 |
| pytailwindcss (dev) | Tailwind standalone CLI from pip, so contributors need no Node.js |
| pytest, pytest-django, factory-boy, freezegun | Tests; freezegun for the `get_up_next` date boundaries |
| ruff, black | Required lint and format |

Vendored static files (no CDN, so pages work on campus Wi-Fi): `htmx.min.js` (~14 KB gz) and `html5-qrcode.min.js`, which loads only on the check-in page.

Things built in-house instead of adding packages:
- the email outbox (one model plus a `send_outbox` command)
- the page-view counter
- the audit log

## 2. Settings and infrastructure

- `config/settings/{base,dev,prod,test}.py`. Tests run on PostgreSQL, because `select_for_update` and the concurrency test need real row locks; SQLite would make the overselling test meaningless.
- `compose.yaml` services:
  - `db` (postgres:16)
  - `web` (Django runserver in dev; gunicorn in prod)
  - `tailwind` (watch, dev profile only)
  - `backup` (daily `pg_dump`, kept for 14 days)
- `compose.yaml` sets `name: cocis-events-hub` explicitly, because this folder's name ends with a space (`"CoCIS "`). I also recommend renaming the folder.
- Makefile targets:
  - `dev`, `test`, `seed`, `lint`, `fmt`, `migrate`, `superuser`
  - `backup` / `restore FILE=…`
- Scheduled jobs: the `cron` profile runs `send_reminders`, `send_outbox` and `expire_orders` every 15 minutes. HANDOVER.md documents the cron lines for a plain VPS.
- `SiteSettings` is a singleton model, editable in the admin. It holds:
  - `show_sponsorship_bar` and `show_contribution_bar`
  - `branding_enabled`
  - donation presets and minimum
  - manual-payment instructions
- Env-only settings: `PAYMENT_PROVIDER`, `FLW_*` keys, SMTP, `USE_S3`.

## 3. Models (additions to the spec)

The spec's models are used as written, plus these changes:

| Model / field | Why |
|---|---|
| `accounts.User`: custom `AbstractBaseUser`, `USERNAME_FIELD="email"` | Email login. Created in migration 0001, before anything else |
| `core.TimeStampedModel` (abstract) | `created_at` / `updated_at` everywhere |
| `EventSeries.kind` [career_week, football, elections, other] | Picks the page layout for a series by kind, not slug, so next year's series needs no code change |
| `events.EventOrganiser` (event, user) | FR-03 lists "organisers", plural; committee members other than the owner can co-manage an event |
| `TicketType.reserved_until` logic lives on `Order.expires_at` | Reservation = pending order not yet expired; stock = total − paid − live pending |
| `Order.expires_at` | 15-minute hold (see Q3 for manual payments) |
| `ContributionRoster` (event, full_name, reg_number, email, expected_ugx) | FR-08 needs to know who **has not** paid; see Q2 |
| `Payment.provider_event_id` unique | Webhook idempotency key |
| `EmailOutbox` (to, subject, html, text, attachments, attempts, sent_at, last_error) | NFR-06 retry queue |
| `ReminderSent` (event, recipient_email, kind[48h,3h]) unique | FR-07 no double-sending |
| `PageView` (path, object_type, object_id, date, count) unique per day | FR-15 page views |
| `football.Tournament` (series 1:1, format, squad_min/max, registration_deadline, rules, pitches) | Per-tournament settings (FT-02, §12) |
| `Match.next_match` + `next_slot[home|away]` | Bracket progression (FT-07) |
| `Election.officers` M2M User | "Their election only" (§7B) |
| `Election.status`, `Position.vote_scope` | Already in the spec; the models leave room for a future `voting` app (EL-09) |
| `Result` edits | Allowed only through a view that writes an AuditLog entry; the admin is read-only once published |

Permissions: roles are Django groups (`Organiser`, `Treasurer`, `Approver`). The Super-admin is `is_superuser`. Object-level checks live in `<app>/permissions.py` functions, for example `can_view_attendees(user, event)`, and are tested directly. Views use one `require(perm_fn)` decorator, and anything without an explicit check is denied.

## 4. URLs

```
/                                      home
/events/  ?view=month|list&type=&audience=&month=YYYY-MM
/events/<slug>/                        event page
/events/<slug>/calendar.ics            .ics
/events/<slug>/rsvp/                   RSVP (free)
/events/<slug>/tickets/                buy tickets
/career-week-2027/                     series overview (generic: /<series-slug>/ resolved via EventSeries)
/career-week-2027/fair/                Fair
/career-week-2027/fair/exhibitors/     exhibitor directory (?q=)
/career-week-2027/dinner/              Dinner & Awards
/career-week-2027/get-involved/        four actions + tiers + enquiry
/career-week-2027/donate/              donation form
/career-week-2027/submit-project/      student project submission (login)
/projects/<slug>/
/partners/                             tiers, sponsors, enquiry
/sponsors/<slug>/                      sponsor profile (Gold/Platinum)
/orders/<reference>/                   order status / manual-payment instructions / success
/tickets/<code>/                       e-ticket (+ /tickets/<code>/qr.png, /ticket.pdf)
/payments/return/<provider>/           browser return → triggers verify()
/payments/webhook/<provider>/          signed webhook (csrf_exempt, signature checked)
/football/<year>/                      tournament (table, fixtures, bracket, stats tabs)
/football/<year>/teams/<slug>/
/football/<year>/matches/<id>/         (+ /score-fragment/ for HTMX polling)
/football/<year>/register/             team registration (login)
/decides/<year>/                       election timeline
/decides/<year>/positions/<id>/        candidates (random order) + /compare/
/decides/<year>/candidates/<id>/
/decides/<year>/results/
/archive/                              past events and series
/search/?q=
/privacy/
/accounts/login/ logout/ handoff/ password-reset/...
/manage/                               dashboard (role-aware)
/manage/events/ new/ <slug>/edit/ submit/ approve/ reject/
/manage/events/<slug>/attendees/ (.csv)  announcements/  checkin/
/manage/projects/                      accept/reject submissions
/manage/payments/ offline/new/ contributions/<event>/ donations/ exports/*.csv
/manage/sponsors/ enquiries/
/manage/football/<year>/ fixtures, live score entry, team approvals
/manage/decides/<year>/ positions, candidate approvals, results
/manage/impact/<event|series>/         print-friendly report
/admin/                                Super-admin only
```

The spec's URLs are kept exactly (`/career-week-2027/…`). They are served by a generic `/<series_slug>/` route, so next year's `career-week-2028` needs no code change. "Career Week" pages are chosen by `EventSeries.kind = career_week`, not by the slug.

## 5. Risks and how each is handled

1. **Overselling under concurrency.** Lock the `TicketType` row with `select_for_update` inside `transaction.atomic`, and count paid plus unexpired pending orders. Tested with threads against PostgreSQL.
2. **Webhook/verify races** (both arrive at once). Lock the `Order` row, and a unique `provider_event_id` makes it idempotent. Tickets are issued only on the pending→paid transition, and the amount and currency are checked against the order.
3. **Flutterwave sandbox access.** The adapter is built against the documented API and tested with recorded fixtures. A live sandbox run needs test keys from you (env vars only). Pesapal-ready method names: `start` / `verify` / `handle_webhook`, plus `initiate_payment` / `query_status` aliases.
4. **Weight budget (< 500 KB, Lighthouse ≥ 85).** No web fonts (system font stack), purged Tailwind (~15 KB), deferred HTMX, WebP thumbnails generated on upload (Pillow) with `srcset`. Lighthouse is checked manually in Milestone 9; CI only checks the page-size budget in a test.
5. **"Works without JS" vs HTMX live scores.** Progressive enhancement: the match page renders fully on the server and has a "Refresh" link. HTMX polling is an add-on. Check-in without JS uses the manual code form.
6. **Personal data.** Attendee views and CSVs go through `can_view_attendees`. Consent checkbox on every personal-data form, and a retention note on the privacy page. Seed data is fictional.
7. **Email deliverability on campus.** Every email goes through the outbox with retry. Ticket links also appear on the success page, so a lost email doesn't lose the ticket.
8. **Handover each year.** Seed and settings are data-driven (series, tiers, tournaments, elections), and HANDOVER.md has a checklist: rotate the Super-admin, reassign groups, create the next series.
9. **Election neutrality.** Candidate order is shuffled server-side per request, and every candidate uses one card template. The Home view never queries candidates (tested). The sponsor context processor is disabled on `/decides/`.
10. **Docker on this machine.** The folder name has a trailing space. Handled by the explicit compose `name:` and quoted paths in the Makefile.

## 6. Open questions (money, permissions, personal data)

Each has a **proposed default**. I'll use the default unless you say otherwise.

**Q1. Sponsorship progress bar: what counts as "raised"?**
Default: only `paid` sponsorships count toward the bar. `pledged` is shown as a lighter second segment labelled "pledged". In-kind sponsorships count at their declared `amount_ugx` value, which the Treasurer enters.

**Q2. FR-08 "who has and has not paid": where does the expected list come from?**
The spec has no list of finalists.
Default: a `ContributionRoster` that the Treasurer uploads by CSV (name, reg no., email, expected amount). A payment is matched to a roster entry by reg number. The per-student amount is an open setting, since UGX 28,000,000 ÷ number of finalists isn't given.

**Q3. Manual-payment orders vs. the 15-minute stock hold.**
With ManualProvider, an order waits for the Treasurer, which can take days, but the spec holds stock for only 15 minutes.
Default: gateway orders hold for 15 minutes; manual orders hold for 72 hours (a setting). After that they expire and stock is released. The Treasurer can still record payment on an expired order if stock remains; if not, they're warned.

**Q4. Do donations count toward the contribution target or the sponsorship bar?**
Default: neither. Donations show as their own total on the series page and in the treasurer dashboard.

**Q5. `get_up_next` "preferring the featured series".**
Default: if the featured series has any published event that hasn't ended, return the earliest one, even if a non-series event starts sooner. Otherwise return the earliest published event that hasn't ended. Elections and football events are included only when no featured-series event is pending.

**Q6. Finalist tickets and reg numbers.**
Default: the reg number must match the roster from Q2, if a roster exists, and one Finalist ticket is allowed per reg number. With no roster, a required field with a format check only.

**Q7. Refunds.**
The `refunded` status exists, but no flow is specified.
Default: the Treasurer can mark an order refunded (audited), which voids its tickets. The money is returned outside the site. Gateway refunds go in GAPS.md.

**Q8. Who can create Organiser/Treasurer accounts?**
Default: the Super-admin only, through the Django admin. There is no public sign-up (removed 2026-12-10).

**Q9. Football head-to-head tie-breaker when 3+ teams are level.**
Default: build a mini-table of matches among only the tied teams (points, then GD, then GF). If teams are still level, sort by name, and show a "decided by organisers" note.

**Q10. Repository and CI.**
There's no git repo yet. Default: `git init` on branch `main` and a GitHub Actions workflow. Nothing is pushed anywhere unless you add a remote.

## 7. Milestone 1 scope (after approval)

- Repo, `.gitignore`, `.env.example`, settings split, compose, Makefile, CI workflow
- Custom User with email login, the role groups (data migration), permissions module skeleton, `TimeStampedModel`, AuditLog, SiteSettings, EmailOutbox
- Base layout (360 px first, neutral theme, skip link, nav, footer with privacy link), privacy page, Home shell
- Tests: user creation, email login, role groups exist, deny-by-default decorator, home renders
- Commit, then stop and summarise.

## 8. Decisions made during the build

| Date | Decision |
|---|---|
| 2026-12-08 | Plan approved with all §6 defaults. |
| 2026-12-08 | Organisers may edit **published** events directly; changes go live at once and the audit log records old and new values (option a). Pending events are withdrawn to draft before editing; cancelled events are final. |
| 2026-12-08 | Only the Treasurer sets an event's budget, sponsorship target and contribution target. |
| 2026-12-08 | Fair 09:00–17:00 and Dinner 18:30–23:00 EAT are placeholder times in the seed; the spec gives dates only. |
| 2026-12-08 | Design pass: layout inspired by the CoCIS/Makerere sites (utility bar, accent stripe, hero with calls to action, quick-link tiles, card grid with date badges, dark multi-column footer). Neutral by default; College colours, logo and organisation name are Site settings used only when branding is on. Official colours and logo to be supplied and approved by the College; nothing copied from the University's site. |
| 2026-12-08 | Use Makerere University colours (user request). Seed turns branding on with green #007a00 (DICTS #009900 deepened to pass WCAG AA with white text), red #ff0000 (stripes; button fill auto-darkened to #eb0000) and black #000000; site name in Book Antiqua per the MakSPH guidelines. Source: Makerere DICTS web publishing guidelines (an approximation, 2022). No University logo: use needs Public Relations Office approval (pro@admin.mak.ac.ug). Confirm final values against the official Branding Guidelines. |
| 2026-12-08 | Football (default, not yet confirmed): each tournament names its organisers (Organiser role); they and the Super-admin approve teams, set fixtures and enter results. Captains edit their squad until the registration deadline. Players' reg numbers are shown only to the captain and organisers. Result edits after full-time are audited. Tournament galleries arrive with the shared gallery in milestone 8. |
| 2026-12-08 | CoCIS Decides is an information page, not an election platform (user decision; supersedes §7B EL-03, EL-05, EL-07 and the Election Officer and Candidate roles). An election is an ordinary event of type Elections: an organiser drafts it and an Approver publishes it. The event page shows how and where to vote, who can vote, the commission's contact, the positions with candidate names (typed in, one per line), debates and other events in the same series, and a link to the official results once the commission posts them elsewhere. `/decides/` lists upcoming and past elections. Neutrality stays: names in random order on every load, no sponsors, never featured on Home. Edits to a published election's details are audited. |
| 2026-12-08 | Milestone 8 defaults (not yet confirmed). **RSVP:** open to visitors without an account (FR-06 asks only for name, email and an optional reg no.), on published free events with no ticket types, until the event starts; one per email per event (case-insensitive). **Reminders:** one email per address per window (an RSVP and a ticket order with the same email get one); someone who signs up inside the 3-hour window gets only the 3-hour reminder. **Impact reports** ("admins only"): the Super-admin and Approvers (lecturers / College admin); totals only, no personal data. **Exports:** organisers download their own events' attendees, tickets and payments; the Treasurer downloads every event's files plus all payments and donations. Every download is audited, and cells starting with = + - @ are neutralised. **Page views:** a per-day counter per event, series, project and tournament page; bots, HTMX fragments and previews aren't counted; no cookies or IPs. **Galleries:** photos belong to an event (its organisers upload) or to a tournament's series (tournament organisers); alt text is required. |
| 2026-12-08 | Ticket types (prices, quantities, sales dates, reg-number and contribution flags) are managed by the **Treasurer only**, at Manage → Payments → Ticket types, matching "only the Treasurer sets budgets and targets". Chosen as the recommended default when the user said "continue". Every create, edit and delete is audited with old and new values. Placed orders keep their price. Quantity can't drop below tickets sold or held. Types with orders can't be deleted. To let organisers set prices for their own events instead, change the `is_treasurer` checks in `tickets/manage_views.py`. |
| 2026-12-08 | Data retention (privacy notice, NFR-04): `purge_personal_data` reports by default and changes data only with `--apply`. It **anonymises** orders, tickets, RSVPs, contribution rosters, donations and provider payloads from events (or donations) dated on or before the end of a financial year that ended more than a year ago. Amounts, references and statuses stay for the accounts. It deletes the reminder log for those events and sponsor enquiries older than two years. The financial year end is a setting, default 30 June (Uganda's financial year), to be confirmed by the Treasurer. The run is audited. Run by hand at handover, not on a schedule, so a person checks the dry run first. |
| 2026-12-08 | Look and layout follow www.mak.ac.ug (user request, from screenshots): green header over a full-width hero, green caption panel with yellow buttons, white panel with a rounded corner, serif red section titles, red date boxes on cream event panels, tinted announcement cards, dark grey footer with a call to action, red back-to-top button. Colours sampled from the screenshots; header green #00a651 deepened to #008642 for WCAG AA, tan labels darkened to #94612f. New setting `brand_highlight` (yellow, needs dark-text contrast). No Makerere logo, photos or text copied; system serif fonts only (no web-font download). |
| 2026-12-08 | Home hero slideshow (user request): photos are `HeroSlide` records the Super-admin manages in the admin (image, required alt text, caption, order, on/off; up to 8 shown). It fades every 6 s with pause/play, previous/next and dot buttons; it pauses on hover and keyboard focus and doesn't autoplay for reduced-motion users (WCAG 2.2.2). Only the first photo loads with the page; each later one loads just before it's shown (500 KB budget). Without JavaScript the first photo shows. The featured-series panel (Buy tickets) stays fixed over the photos. Seed photos are generated placeholders. **Makerere badge** (user request): shown in the header when branding is on, from the existing logo setting. It is never committed (spec §10 "no real logos"); the seed loads it from the git-ignored `local/brand/badge.png` if present. Using it still needs the College's approval (Public Relations Office). |
| 2026-12-09 | **Real photos** (user request: "photos of Ugandan and African universities"). Used **Makerere photos only**: photos of other universities on a CoCIS site would mislead visitors about where events happen. Nine photos from Wikimedia Commons, all CC BY-SA 4.0, stored in `core/seed_photos/` (1600 px) with `credits.json`. The seed uses them for the home slideshow (7), five event covers and the Career Week hero. Licence attribution is shown on each slide and event photo and listed at `/photo-credits/` (footer link). Alt text describes what is really in each photo, not the fictional event it illustrates. New optional credit fields on slides, event covers and series heroes for any photo that isn't the committee's own. |
| 2026-12-09 | **Own design, not a copy of mak.ac.ug** (user request). Kept: Makerere green, red and yellow, the photos, the badge. Changed: bold sans headings instead of serif, monospace "kicker" labels (a computing college), pill buttons, rounded cards, a green-yellow-red stripe under the header, a deep green-black (#0e2a1c) for the header and footer instead of Makerere grey, the hero headline on the left over the slideshow with the Up next event as a ticket (notched card, live day/hour/minute countdown), quick-action tiles, the next six events as photo cards, a green call-to-action card in the footer. Still system fonts only; WCAG AA contrast checks still apply. |
| 2026-12-09 | **Dinner tickets from the committee's posters** (user decisions). Single UGX 120,000, Couple UGX 200,000 (one ticket, both names, one QR code, admits 2), Alumni UGX 150,000; **open to anyone** (no registration number). Replaces the UGX 0 Finalist/Guest placeholders (§12). **All three count toward the UGX 28,000,000 student contribution target.** **Installments:** deposits 20,000 / 50,000 / 60,000; the buyer chooses "pay in installments" at checkout, which always uses manual payment; the Treasurer records each payment; the order is held 72 h for the deposit, then the seat is held until paid in full or released by the Treasurer (refund); money received is never forfeited automatically; e-tickets are issued when the total is covered; installment money counts toward contributions as it arrives (and through the ticket once paid, never twice). **Placeholder:** balance due 13 Mar 2027 (a week before), until the committee sets it. Dinner starts 15:00 with the red carpet (poster). The poster contact numbers were not added to the site (personal numbers; set them in Site settings if the committee wants them public). |
| 2026-12-09 | **Installment ticket reveal and reminders** (user request). The buyer's order page shows the ticket revealed in stages as confirmed money comes in: deposit → header (event, date, venue); 25% → names; 50% → seat details; 75% → a blurred decoy QR; 100% → the real QR, PDF download and email (tickets still exist only once fully paid). Buyers report payments ("I've paid": amount + MoMo/bank transaction ID); **only the Treasurer's confirmation counts** (Confirm records an offline payment for the amount actually received; Not found emails the buyer). Reminders through `send_reminders` (every 15 min, never twice): deposit in the last 24 h of the hold; balance 14/7/3/1 days before the date and a nudge every 30 days before that (settings `INSTALLMENT_REMINDER_DAYS`, `INSTALLMENT_NUDGE_EVERY_DAYS`); once when overdue; none once the balance is paid or fully reported. Installments stay manual (no online gateway for part payments). |
| 2026-12-09 | **Site name: CoCIS Connect** (user decision; replaces the §12 placeholder "CoCIS Events Hub"). The Super-admin can still change it in Site settings; a migration renames sites still on the old default. **Design system** (user request): Fraunces/Outfit, h1 60/h2 38 red/h3 38 green/body 19 px, #154229 title band, #F9C74F CTAs, white page, 1320 px width, article-list news; tokens in `core/assets/input.css`. **The nav bar keeps its original look** (dark green, stripe, no CTA button; see-through over the home photos): the user preferred it to the #00A651 bar. |
| 2026-12-09 | **Public progress bars hidden** (user decision): the sponsorship and student-contribution bars (CW-01) are off by default and switched off by a migration; the Super-admin can turn them on in Site settings. Totals stay in the Treasurer area (FR-08). The "Featured · Presented by" label is removed from the home hero; the Gold sponsor keeps "Presented by" in the home partners section and on Career Week pages. |
| 2026-12-09 | **Admin on its own address** (user request). `/manage/` has its own look (admin top bar, dark sidebar, no public nav) and, when `ADMIN_SITE_URL` is set, its own host (e.g. admin.example.org; `admin.localhost:8000` in dev). Each address redirects to the other; sign-in cookies are per host, so committee members sign in on the admin address. Emails to the committee link to the admin address. |
| 2026-12-09 | **Two sample accounts only** (user decision; replaces §10 "one user per role"). `make seed` creates `superadmin@example.com` and `treasurer@example.com` (password `changeme`, dev only). The Treasurer owns the sample events and tournament; the Super-admin is recorded as approver. Other roles are given to real people through the Django admin. Role behaviour is still covered by test fixtures. |
| 2026-12-09 | **Overview by role** (user decision). The Treasurer's overview and menu are about the Dinner only (payments to confirm, tickets, installments, contributions, seats, check-in); donations and sponsorships stay reachable under "Other money". The Super-admin's overview is the whole site (events, approvals, page views, partners, football, people, activity) with no Dinner money. |
| 2026-12-09 | **Super-admin edits all content** (user decision; extends §4 "Only Approvers publish"). The Super-admin counts as organiser of every event (edit, announcements, programme, Fair projects, awards, galleries, check-in, elections details) and can create and publish/reject events. Money stays with the Treasurer: payments, donations, contributions, ticket prices and sponsorships are not opened to the Super-admin. Every change is still written to the AuditLog. |
| 2026-12-10 | **Football teams by programme and year** (user decision; replaces §10 "8 teams, 2 groups"). One team per course and year of study: BSSE years 1–4, BIST 1–3, CS 1–3, BLIS 1–3 (13 teams). Format: 4 groups of 4/3/3/3, mixed so no group has two teams from one programme; top two of each group go to the quarter-finals (A1–B2, C1–D2, B1–A2, D1–C2), then semi-finals, third place and final. Player names stay fictional. |
| 2026-12-10 | **Partners without tiers on the public site** (user decision; changes FR-10, FR-11, CW-01 logos, CW-06, CW-07, CW-09). No tier names, tier cards, slots or "Presented by"; every partner logo is the same size, listed alphabetically; every partner has a profile page. No "Become a partner" link, sponsor enquiry form or Sponsor action button. Tiers stay in the admin, where the Treasurer tracks sponsorship money by tier and placement still decides which events show which partner. Exhibitor enquiries stay ("Ask to exhibit"). |
| 2026-12-10 | **Header and footer** (user decision). No search icon in the bar (Search is in the footer); nav links spread across the bar. Footer redesigned: a quiet "Never miss a CoCIS event" row instead of the floating green banner, brand and contact column, three link columns (two on phones). |
| 2026-12-10 | **Admin sidebar and dashboards** (user decision). No "Administration" or "Reports" sections in the sidebar; the Super-admin gets two plain links (People, Site images) under Overview. Impact reports (FR-15) and the activity log keep their pages but are not in the menu. Dashboards restyled (coloured tiles, money panel, progress rings). |
| 2026-12-10 | **Site images page** (user request). `/manage/images/` lists every picture on the site by where it shows (logo, slideshow, series banners, event covers, flyers, news, gallery, partner and team logos, project photos) with its own simple Add / Change / Remove pages (not the Django admin): a preview, the file, a required description and a few related fields. Uploads are re-saved without EXIF/GPS. For pictures that belong to something bigger (event cover, partner or team logo, series banner, news photo, project photo, site logo), Add first asks which one and Remove clears only the picture. Every change is audited. |
| 2026-12-10 | **Launch without sample data** (user decision). `manage.py remove_sample_data` (dry run unless `--confirm`; `make remove-samples ARGS=--confirm`) deletes the sample accounts, sample events, sponsors, exhibitors, projects, pitch slots, nominees, football players and fixtures, candidate names, all Dinner ticket types (real prices to be entered by the Treasurer) and every test order, payment, donation, RSVP, page view and activity-log entry. Keeps the Career Week series with Fair and Dinner, Football 2026 with its 13 teams, CoCIS Decides 2026 events and positions, award categories, tiers, photos and The ICT Symposium 2025 (a real past event from local photos). Needs your own Super-admin first (`createsuperuser`); kept events move to that account. `make seed` stays for local demos and tests. |
| 2026-12-10 | **More depth in the copy** (user request). New editable fields: `SiteSettings.about` (About page `/about/`, first paragraph on the home page) and `EventSeries.about` (series pages), plus an FAQ model (per series or site-wide) edited in the admin. The Fair and Dinner pages now show the event write-up. `manage.py load_site_copy` loads the text: only true, evergreen copy (what, who, how to take part); no invented history, quotes, numbers or people. It also adds four factual notices from the committee. |
| 2026-12-10 | **Tickets sold by a ticketing partner** (user decision; replaces §8 purchase, stock holds, e-tickets and check-in, FR-08's ticket part, CW-06's target and the 2026-12-09 ticket, installment and reveal decisions). The partner's ready-made module is shown **on our pages** (iframe or script, origins allow-listed in `TICKETING_EMBED_ORIGINS` and the CSP) on **every paid event**, the Dinner page included. The Dinner page keeps its information (date, venue, About the night, evening programme, awards) with a Tickets slot that reads "coming soon" until the module is connected. Our own ticket types, orders, installments, payment notices, e-tickets, QR/PDF, door check-in and `expire_orders` are removed. The partner reports sales through a **signed webhook** (HMAC-SHA256, 5-minute window, idempotent per delivery, older updates ignored); we publish a public **events feed**. The **Treasurer's ticket and contribution figures come from those sales** and are shown apart from the donations and sponsorships recorded here. Free events keep RSVP; donations stay. Ticket buyers are not emailed by us (the partner contacts them); their details follow the RSVP retention rule. Contract: docs/TICKETING_INTEGRATION.md. |
| 2026-12-10 | **Student Hub** (user request). A new section `/hub/`, in the main menu after Events, where the committee shares opportunities and resources with students of every class: internships, jobs, hackathons, scholarships, competitions, training and resources. Each post has a kind, a title, who offers it, a summary and details, a link, an optional deadline (posts close by themselves after it), a place, who it's for, an optional picture (alt text required, EXIF removed) and a "feature at the top" option. Filters by kind, search, "Closing soon", closed posts kept under "See closed". The page shows "Join the group" when the Super-admin sets the group invite link (Site settings → Student Hub group link). **Default chosen (change if the committee prefers otherwise):** Organisers and the Super-admin post; posts go live at once (no approval step), each poster edits their own, the Super-admin edits all; every change is audited. Hub posts appear in site search and on the Site images page. |
| 2026-12-10 | **No student accounts** (user: "student account is not needed anywhere"). Public sign-up (`/accounts/signup/`) and the sign-up email-domain setting are removed; sign-in is for the committee. The Super-admin creates any account in the Django admin. Football captains and Career Fair project submitters need an account the Super-admin creates for them. **Sign-in across the two addresses:** a committee member who signs in on the public site is passed to the admin address by a signed link that works once within 60 seconds, so they sign in only once; the CSP `form-action` allows both addresses. |
| 2026-12-10 | **The Dinner is called "CoCIS Dinner"** (user), replacing "Finalists' Dinner and Industry Connect" from the build spec. The event title is "CoCIS Dinner 2027"; its address (`/events/finalists-dinner-2027/`) is kept so shared links still work. `load_site_copy` renames the old title, FAQ and notice in place. The Dinner page is redesigned quietly (warm white, ink type, no red glow or gold effects), and the flyers carry the colour. The **instalments flyer** now sits beside the tickets on the Dinner page under "Pay in instalments"; the event page shows only the main flyer. |
| 2026-12-10 | **Organisers: "CoCIS Organising Committee"** (user). Event pages say "Organised by CoCIS Organising Committee" instead of listing members by name. The name is a site setting (`SiteSettings.organiser_name`). The privacy notice and the Career Week write-up use it too. |
| 2026-12-10 | **Sign-in made dependable** (user: login problems). On a developer's computer the admin no longer has its own address (`ADMIN_SITE_URL` is empty): one address, one sign-in, one saved password in the browser. Two addresses had meant two saved passwords, and an old one was being filled in. The separate admin address stays available for production. The sign-in form forgives spaces around the email and password, explains a failed attempt (Caps Lock, old browser-saved password) and has "Show password". Signed-in people can change their own password at `/accounts/password/`, linked from the dashboard header; each change is audited. |
| 2026-12-10 | **Hosting: Railway, deployed by GitHub Actions** (user). A private GitHub repository. CI runs lint, tests on Postgres 16, the migration check, `check --deploy` and a production-image smoke test on every push and pull request; Railway deploys `main` from GitHub itself, with Wait for CI on, so only a push that passes every check is deployed (11 Dec 2026; replaced the `railway up` job). One Railway web service plus Railway Postgres; uploads on a Railway volume (`/app/media`); the 15-minute jobs run inside the web service. Email starts **off** (`EMAIL_ENABLED=false`): mail waits in the outbox until a provider is chosen. Details in docs/DEPLOYMENT.md. |
| 2026-12-12 | **Tickets and money live on Custospark only; Treasurer side removed** (user: "delete and bring down the entire side of the treasurer … we will use one for custospark"; choices: "Everything Treasurer", remove the API key, "Remove Donate and the bars"). Removed: the Treasurer role (its members became Organisers, migration `accounts.0004`), the Finance pages, ticket sales sync and instalment records, the Custospark API connection and `CUSTOSPARK_API_KEY`, the Dinner money block on the dashboard, donations (Donate button, page, donor wall), payment providers, and both Career Week progress bars. Kept: each event's ticket page link (`ticketing.TicketingLink.link_url`), set by the Super-admin, which every ticket button opens. Sponsors and enquiries moved to the Super-admin. Replaces spec §4 Treasurer, §8 payments/donations, FR-08 and CW-01 bars. |
| 2026-12-12 | **Shorter footer** (user). Removed the "Never miss a CoCIS event" band, the "Student events at CoCIS…" line and the About / Privacy / Photo credits links. Privacy stays linked from every consent checkbox and About from the top menu. |
