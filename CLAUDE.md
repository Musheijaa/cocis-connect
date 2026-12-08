# CoCIS Events Hub – Build Spec

This is the build spec for this repository. Follow it for every milestone. Approved decisions and clarifications are kept in `docs/PLAN.md`. Where the two differ, PLAN.md wins.

## 1. Role and goal
Build **CoCIS Events Hub**, a production-ready, mobile-first website for student events at the College of Computing and Information Sciences (CoCIS), Makerere University, Uganda.

The site does three jobs:
1. **Visibility.** One place where students, lecturers, sponsors and industry see every CoCIS student event.
2. **Career Week 2027.** The launch event joins the Career Fair (student projects and pitching) and the Finalists' Dinner (awards) into one programme. Any visitor can see what's next and buy a ticket, donate, sponsor or exhibit.
3. **Continuity.** Organising committees publish their own events. The site is handed to the next class each year.

The site also runs two other recurring flagship programmes: the CoCIS Football Tournament (§7A) and CoCIS Decides, the student elections (§7B).

Output: a working Django repository that runs locally with one command. It must include tests, seed data and a README. Work in the milestones in §11, and stop at the end of each one to summarise.

## 2. Fixed facts (use exactly)
| Item | Value |
|---|---|
| Programme | CoCIS Career Week 2027 |
| Career Fair | Thu 18 Mar 2027, CoCIS, Makerere University. Student project showcase, pitching, employer exhibitors |
| Finalists' Dinner and Industry Connect | Sat 20 Mar 2027, Arirang Hotel, Kampala. Awards night for the Class of 2027 |
| Currency | UGX, whole numbers, comma thousands (e.g. UGX 41,790,500) |
| Time zone | Africa/Kampala (EAT, UTC+3) |
| Career Week budget | UGX 69,790,500 (Fair 25,690,500; Dinner 44,100,000) |
| Student contribution target | UGX 28,000,000 (Dinner) |
| Sponsorship target | UGX 41,790,500 (Fair 25,690,500; Dinner 16,100,000) |

Sponsor tiers are stored as **data**, not code:
| Tier | Slots | Minimum (UGX) | Visibility |
|---|---|---|---|
| Gold (Lead Sponsor) | 1 | 12,000,000 | "Presented by" on all Career Week pages, homepage banner, featured profile |
| Platinum | up to 3 | 6,000,000 | Large logo on Career Week, Fair and Dinner pages; profile with jobs link |
| Silver | up to 6 | 2,000,000 or in-kind | Logo on the event supported and on the Partners page |
| Exhibitor | open | 0 | Listing in the Career Fair exhibitor directory |

## 3. Tech stack and structure
- Python 3.12, Django 5.x, PostgreSQL 16 (SQLite allowed for tests).
- Django templates, HTMX, Tailwind CSS. No SPA. Pages work without JS, except QR scanning.
- Django auth with email login. Visitors never need an account to browse, buy, donate or send an enquiry.
- Email: console in dev, SMTP from env in prod.
- `qrcode` for e-tickets; `html5-qrcode` for scanning, with manual code entry as the fallback.
- Media: local in dev; S3-compatible storage via django-storages, switched on by an env var.
- django-environ + `.env.example`. No secrets in the repo.
- `docker compose up` starts web and db. Makefile targets: `make dev`, `make test`, `make seed`.
- pytest-django, ruff, black, and a GitHub Actions workflow running lint and tests on every push.

Apps: `config/` (settings base/dev/prod, urls, wsgi), `accounts/`, `events/`, `programme/`, `sponsors/`, `tickets/`, `payments/`, `archive/`, `core/`. Add `football/` and `elections/` for §7A/7B.

## 4. Users and roles (Django groups + object-level checks, deny by default)
| Role | Who | Can |
|---|---|---|
| Visitor | Anyone | Browse published content; buy tickets; donate; send sponsor/exhibitor enquiry |
| Student | Signed-in CoCIS student | Visitor rights + RSVP to free events, see own tickets, submit a Fair project |
| Organiser | Committee member | Create/edit own events as drafts, post announcements, view/export own events' attendees and payments, check people in |
| Treasurer | Named committee member | Organiser rights + all payments, donations, contribution targets; record offline payments |
| Approver | Lecturer or College admin | Publish or reject drafts, with a reason |
| Super-admin | Class ICT lead | Manage users, roles, tiers, site settings; hand ownership to the next class |
| Election Officer | Electoral commission member | Manage positions, approve candidates, publish results — for their election only |
| Candidate (flag on User) | Election candidate | Edit only their own candidate profile |

Rules: Organisers see attendee personal data only for events they own. Only Approvers publish (this sets `published_at` and `approved_by`). Every change to payments, roles or event status is written to an AuditLog.

## 5. Data model
Money is integer UGX (`PositiveBigIntegerField`). Datetimes are timezone-aware. Every model has `created_at` and `updated_at`.

```
User            email (login), full_name, phone, reg_number?, programme?, year?
EventSeries     name, slug, year, description, hero_image, theme_color
Event           series?, title, slug, type[career|social|tech|guild|awards|sports|elections|other],
                audience[all|finalists|programme], starts_at, ends_at, venue, map_url,
                summary, body, cover_image, status[draft|pending|published|rejected|cancelled],
                owner, approved_by?, published_at?, rejection_reason?,
                is_paid, contribution_target_ugx?, order_in_series
Announcement    event, title, body, pinned, published_at
ProgrammeItem   event, starts_at, ends_at, title, location, speaker?
Project         event (Fair), title, slug, team_name, members (text), programme,
                summary, image?, demo_url?, repo_url?, pitch_slot?, status[submitted|accepted|rejected]
PitchSlot       event, starts_at, room, project?
AwardCategory   event (Dinner), name, description, order
Nominee         category, name, project?, citation, is_winner
SponsorTier     name, rank, min_amount_ugx, max_slots?, benefits (text), allows_in_kind
Sponsor         name, slug, logo, website, about, jobs_url?, contact_name, contact_email, phone
Sponsorship     sponsor, series, tier, amount_ugx, in_kind_description?,
                status[enquiry|pledged|paid|cancelled], events (M2M), allocated_to?
Exhibitor       sponsor?, company_name, booth, roles_offered, website, event (Fair)
SponsorEnquiry  company, contact_name, email, phone, tier_interest, message, handled
TicketType      event, name, price_ugx, quantity_total?, sales_start, sales_end,
                requires_reg_number, counts_toward_contribution
Order           reference (unique, human-readable), buyer_name, email, phone, total_ugx,
                status[pending|paid|failed|refunded|cancelled], provider, provider_ref?, paid_at?
Ticket          order, ticket_type, holder_name, reg_number?, code (unique, random),
                checked_in_at?, checked_in_by?
Donation        series, name?, email, amount_ugx, message?, is_anonymous, provider, provider_ref?, status, paid_at?
Payment         generic per provider transaction (order or donation), raw_payload (JSON), status, amount_ugx
OfflinePayment  order?, amount_ugx, method[cash|bank|momo], recorded_by, note
RSVP            event, user?, name, email, reg_number?, attended
GalleryImage    event, image, caption, order
AuditLog        actor, action, object_type, object_id, changes (JSON), at
SiteSettings    singleton: site_name, contact_email, social links, featured_series
-- Football --
Team            tournament(series), name, slug, programme, colours, captain(user), status, logo?
Player          team, name, reg_number, shirt_number
Match           tournament, stage[group|r16|qf|sf|3rd|final], group?, home, away, kickoff_at,
                pitch, status, home_score, away_score, home_pens?, away_pens?
MatchEvent      match, type[goal|own_goal|yellow|red], player, team, minute
-- Elections --
Election        series, title, slug, stage dates (nominations_open ... results_at), rules, status
Position        election, title, description, eligible_voters (text), order
Candidate       position, user, display_name, photo, programme, year, slogan, manifesto,
                manifesto_pdf?, social_links (JSON), status[draft|pending|approved|withdrawn]
Debate          election, event (FK Event), positions (M2M), stream_url?, recording_url?
Result          position, candidate, votes, published_at, published_by
PositionTurnout position, registered_voters?, votes_cast, spoilt
```
Page views: a simple per-day counter model. No third-party tracking.

## 6. Pages and features (done only when the acceptance criteria pass as automated tests)
- **FR-01 Home `/`**: Up next banner (CW-02), featured series hero, next 6 published events, pinned announcements, sponsor logos by tier.
- **FR-02 Calendar `/events/`**: month and list views; filter by type/audience via query string; published only, upcoming first.
- **FR-03 Event page `/events/<slug>/`**: title, date/time in EAT, venue, map link, programme, organisers, sponsors, announcements, countdown to start. Past events show a gallery link instead.
- **FR-04 Sharing**: OG and Twitter meta on every event, project and series page; share buttons for WhatsApp, X and LinkedIn.
- **FR-05 Add to calendar**: `.ics` per event + Google Calendar link.
- **FR-06 RSVP** (free events): name, email, optional reg no.; duplicate email per event rejected; confirmation email.
- **FR-07 Reminders**: `send_reminders` command emails RSVPs and ticket holders 48 h and 3 h before start; safe every 15 min via cron, never sends twice.
- **FR-08 Contribution tracking**: treasurer dashboard shows collected (online + offline), target, %, and who has and hasn't paid.
- **FR-09 Exports**: CSV of attendees, tickets, payments, donations (Organisers for own events; Treasurer for all).
- **FR-10 Partners `/partners/`**: sponsors grouped by tier rank; tier cards with benefits and slots left; enquiry form.
- **FR-11 Logo placement**: size and position follow tier rank; Gold shows "Presented by" on all series pages.
- **FR-12 Exhibitors `/career-week-2027/fair/exhibitors/`**: company, booth, roles; searchable.
- **FR-13 Announcements**: organisers post to their event; pinned ones show on Home and the event page.
- **FR-14 Archive `/archive/`**: past events with gallery, winners, sponsor thank-yous.
- **FR-15 Impact report**: per event and per series, admins only, print-friendly: page views, RSVPs, tickets sold, check-ins, donations, sponsors.
- **FR-16 Organiser area `/manage/`**: own events, drafts, approvals queue (Approvers), payments (Treasurer). Not the Django admin, which is for the Super-admin.
- **FR-17 Approval flow**: draft → pending → published | rejected (with reason); the organiser is emailed on each change.
- **FR-18 Search**: one box across events, projects and sponsors.

## 7. Career Week (Fair + Dinner as one journey)
- **CW-01 `/career-week-2027/`**: hero with a two-step timeline (Fair 18 Mar → Dinner 20 Mar); progress bars for sponsorship vs 41,790,500 and contributions vs 28,000,000; both bars can be hidden in settings.
- **CW-02 Up next**: `get_up_next(now)` returns the next published event that has not ended, preferring the featured series. Tests: before 18 Mar → Fair; after the Fair ends → Dinner; after the Dinner → next event or None.
- **CW-03 Fair `/career-week-2027/fair/`**: projects gallery filterable by programme; pitching schedule; exhibitors teaser; `/projects/<slug>/`.
- **CW-04 Dinner `/career-week-2027/dinner/`**: categories; nominees once published; winners once `is_winner` is set; nominees linked to a project show "Pitched at the Career Fair" with a link.
- **CW-05**: shared sub-nav: Overview · Career Fair · Dinner & Awards · Partners · Get involved.
- **CW-06 Action bar**: sticky bottom bar on mobile, header buttons on desktop: Buy ticket, Donate, Sponsor, Exhibit. No login. Buy ticket goes to the next event with tickets on sale.
- **CW-07 `/career-week-2027/get-involved/`**: the four actions, the tier table, an enquiry form.
- **CW-08**: signed-in students submit a Fair project; Organiser acceptance is needed before it appears.
- **CW-09**: Gold sponsor is "Presented by" on all three pages; Platinum and Silver logos show on the events they are allocated to.
- **CW-10**: after the week, the series page becomes a recap: winners, gallery, thank-yous, "See you next year".

## 7A. Football `/football/<year>/`
FT-01 tournament page (hero, dates, venues, rules, format per tournament: groups+knockout or league, sponsors, Up next match) · FT-02 team registration (captain; squad name/reg/shirt; organiser approves; squad limit and deadline are settings) · FT-03 fixtures by date and by team · FT-04 live scores and status (scheduled, live, half-time, full-time, postponed); match page polls via HTMX every 30 s while live · FT-05 goals (scorer, minute, own goal) and yellow/red cards · FT-06 computed league table: 3/1/0; tie-breakers points, GD, GF, head-to-head; columns P W D L GF GA GD Pts; only full-time results count · FT-07 knockout bracket QF→final; penalties stored for drawn knockouts · FT-08 top scorers and discipline · FT-09 champion, top scorer, player of the tournament, gallery · FT-10 WhatsApp share cards ("Final score: Team A 2–1 Team B").

## 7B. CoCIS Decides `/decides/<year>/` (information hub; no voting in v1)
EL-01 timeline with the current stage highlighted; rules; commission contacts · EL-02 positions with who can vote and stand · EL-03 candidate profiles (photo, programme/year, position, slogan, manifesto + optional PDF, socials); candidates edit their own; the Election Officer approves · EL-04 **neutral**: random order on each load, identical cards, never featured on Home, no sponsors on election pages · EL-05 side-by-side compare per position · EL-06 debates with stream and recording links · EL-07 only the Election Officer publishes results per position (votes, turnout, winner), marked "Official" with the time; edits after publishing need an audit entry; publishing is behind a setting until the commission approves · EL-08 archive · EL-09 online voting is out of scope; keep the models extensible.

## 8. Payments, e-tickets, check-in
- A `PaymentProvider` Protocol with `start(payable, return_url)`, `verify(provider_ref)` and `handle_webhook(request)` (signature checked).
- `ManualProvider` (default): the order stays pending with instructions; the Treasurer records an OfflinePayment to mark it paid.
- Gateway adapter: Flutterwave sandbox (MoMo MTN/Airtel + card), with Pesapal-ready method names; chosen by `PAYMENT_PROVIDER`.
- Never trust the browser: an order is paid only after `verify()` or a signed webhook confirms amount and currency. Idempotent; no double tickets.
- Stock is reserved for 15 min while pending, with `select_for_update`; no overselling.
- Purchase: type + quantity → buyer name/email/phone + one holder per ticket (+ reg no. where required) → pay → success.
- E-ticket: random 10-char code + QR; HTML email with a PDF attachment; `/tickets/<code>/`.
- Paid tickets whose type has `counts_toward_contribution` add to the Dinner contribution total.
- Donations: presets 20,000 / 50,000 / 100,000 or custom (min 5,000); optional name and message; anonymous option; email receipt; donor wall shows non-anonymous donors only.
- Sponsorship: the enquiry emails the committee; payments are recorded offline by the Treasurer (invoice, not checkout).
- Check-in `/manage/checkin/<event>/`: camera QR scan + manual fallback; green = valid (holder + type), amber = already checked in (with time), red = invalid or another event. Must work on slow connections.

## 9. Non-functional
NFR-01 mobile-first at 360 px · NFR-02 Home and event pages < 500 KB, WebP/srcset/lazy images, Lighthouse mobile ≥ 85 · NFR-03 WCAG 2.1 AA, alt text required on uploads · NFR-04 Uganda DPPA 2019: minimal fields, privacy page, consent checkbox on every personal-data form · NFR-05 HTTPS, secure cookies, CSRF, rate limits on forms and login, webhook signatures, images only and < 5 MB, `check --deploy` passes · NFR-06 daily DB backups with a documented restore; DB-backed email outbox with retry · NFR-07 neutral branding; CoCIS/Makerere branding behind a setting · NFR-08 README, docs/HANDOVER.md, type hints, no business logic in templates, < 15 min onboarding.

## 10. Seed data, tests, done
`make seed` loads: the Career Week 2027 series + Fair + Dinner (§2 facts); 4 tiers; 8 projects, 4 pitch slots, 4 award categories with nominees; 3 fictional sponsors marked as samples; "Finalist" and "Guest" ticket types at UGX 0; a football tournament (8 teams, 2 groups, group fixtures, some FT results, bracket from semis); an election (3 positions, 2–3 fictional candidates each, 1 debate, no results); one user per role with password `changeme` (dev only). Fictional names only; no real logos.

Tests must cover: get_up_next at each date boundary; approval flow and permissions (an Organiser can't see another's attendees); stock reservation, expiry, no overselling under concurrency; payment verify + webhook idempotency (fake provider); check-in valid / duplicate / wrong event; contribution totals online + offline; CSV exports; league table points + every tie-breaker + live/postponed excluded; bracket progression incl. penalties; election neutrality, Officer-only results, candidates editing only their own profile.

Done: `docker compose up` + `make seed` → working site at localhost:8000; tests and lint green in CI; every FR/CW/FT/EL/NFR implemented or listed in `docs/GAPS.md` with a reason; README (setup, env vars, roles, deployment); `docs/HANDOVER.md`.

## 11. Build order and working rules
1 Foundation · 2 Events · 3 Career Week · 4 Sponsors · 5 Tickets & payments · 6 Football · 7 CoCIS Decides · 8 Extras (RSVP, reminders, announcements, archive, impact, search, exports) · 9 Hardening.

- Commit after each milestone, then **stop** and summarise: what works, how to try it, open issues.
- If a requirement is unclear or two conflict, **ask**. Don't guess on money, permissions or personal data.
- UGX amounts, dates and tier data live in the DB or settings, never hard-coded in templates.
- Boring, well-known packages; justify each new dependency in one line in the commit message.

## 12. Placeholders (setting or seed value until decided)
Site name "CoCIS Events Hub" at localhost · ManualProvider default, gateway in sandbox · Finalist/Guest at UGX 0 · 4 sample award categories · Dinner budget 44,100,000 (45,100,000 under review) · tier names editable · donation presets 20k/50k/100k, min 5k · branding off · football dates/format/squad size/rules per tournament · election positions/timeline entered by the Officer · results publishing behind a setting, off by default.

Out of scope for v1: native app, SMS reminders, multi-language.
