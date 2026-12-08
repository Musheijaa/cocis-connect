# Requirements status and gaps

Each requirement from the spec (`CLAUDE.md`) with its status.
- ✅ built, with automated tests
- ◐ built with a stated limit
- ✗ not built (the reason is given)
- ⇄ changed by a decision recorded in `docs/PLAN.md` §8

Last updated 8 Dec 2026 (end of Milestone 9). The test suite passes, and CI runs lint, the migration check, the tests and `check --deploy`.

## Gaps and limits

These are the items marked ◐, ✗ or ⇄ below, in one place.

| # | Gap | Why | Suggested next step |
|---|---|---|---|
| G1 | **Ticket types are managed only in the Django admin** (Super-admin), not in `/manage/` | Ticket prices are money; who may set them (Organiser, Treasurer or both) hasn't been decided | Decide, then add a ticket-type page to the Treasurer or Organiser area |
| G2 | **Data retention isn't automated** | The privacy notice promises deletion after the financial year + 1 (enquiries after 2 years), but the exact rules need the committee's sign-off | A `purge_personal_data` command run at each handover (HANDOVER §7 covers the manual process) |
| G3 | **Lighthouse ≥ 85 isn't measured automatically** | Lighthouse needs a browser in CI; this build checks the page-weight budget (< 500 KB) in a test instead | Run Lighthouse (mobile) on the live site before launch; add Lighthouse CI if wanted |
| G4 | **WCAG 2.1 AA: automated checks only** | Tests check one h1, `lang`, alt attributes, labelled form fields and unique ids on 28 pages. Colour contrast is checked for brand colours. No screen-reader or keyboard-only audit has been done | A manual audit (NVDA / TalkBack, keyboard only) before launch |
| G5 | **Flutterwave is tested with recorded responses, not a live sandbox** | No sandbox keys in this environment | Put TEST keys in `.env` and do one MoMo and one card purchase (HANDOVER §6) |
| G6 | **Pesapal**: only the method names are ready (`initiate_payment` / `query_status`) | Out of scope for v1 (spec §8) | Add `payments/providers/pesapal.py` with the same interface |
| G7 | **Gateway refunds** are recorded on the site, but the money goes back outside it | Spec has no refund flow (PLAN Q7) | Call the provider's refund API from `refund_order` |
| G8 | **Off-site backup copy** isn't automated | Depends on where the committee keeps backups | `rclone` cron line (HANDOVER §5) |
| G9 | **HSTS preload** is off | One-way commitment; the final domain isn't chosen | Turn on once the domain is final (HANDOVER §4) |
| G10 | **Official Makerere colours and logo** aren't confirmed | Logo use needs PR Office approval; colours are from DICTS guidelines, deepened for contrast | Confirm with the College, then set them in Site settings |
| G11 | **Open money placeholders**: Dinner budget 44,100,000 (45,100,000 under review); the per-finalist contribution amount | Spec §12 | The Treasurer updates them in the event / roster |
| G12 | **CoCIS Decides is reduced to an information page** ⇄ | User decision, 8 Dec 2026: no candidate profiles, approvals, comparison or result publishing, and no Election Officer or Candidate roles | If wanted later, it's a new feature (EL-03, EL-05, EL-07 below) |

## Site features (FR)

| ID | Status | Notes |
|---|---|---|
| FR-01 Home | ✅ | Up next, featured series hero, next 6 events, pinned announcements, sponsor logos by tier; elections never featured |
| FR-02 Calendar | ✅ | Month and list views, filters by type / audience / series, upcoming first, past list |
| FR-03 Event page | ✅ | EAT times, venue, map, programme, organisers, sponsors, announcements, countdown; past events show gallery and winners |
| FR-04 Sharing | ✅ | OG and Twitter meta; WhatsApp, X, LinkedIn on event, project, series and tournament pages |
| FR-05 Add to calendar | ✅ | `.ics` and Google Calendar link |
| FR-06 RSVP | ✅ ⇄ | Visitors as well as students can RSVP (PLAN 8 Dec, Milestone 8 defaults); duplicate email rejected; confirmation email; consent |
| FR-07 Reminders | ✅ | `send_reminders`, 48 h and 3 h windows, never twice (unique `ReminderSent`) |
| FR-08 Contribution tracking | ✅ | Online + offline totals, target, %, roster of who has and hasn't paid (PLAN Q2) |
| FR-09 Exports | ✅ | Attendees, tickets, payments per event (Organiser of that event, Treasurer, Super-admin); all payments and donations (Treasurer); audited; CSV-injection safe |
| FR-10 Partners | ✅ | Grouped by tier rank, tier cards with benefits and slots left, enquiry form |
| FR-11 Logo placement | ✅ | Size and placement from tier data; Gold "Presented by" on all series pages |
| FR-12 Exhibitors | ✅ | Searchable directory |
| FR-13 Announcements | ✅ | Organiser page per event; pinned ones on Home and the event page |
| FR-14 Archive | ✅ | `/archive/` by year with photos; galleries; winners; sponsor thank-yous |
| FR-15 Impact report | ✅ ⇄ | Per event and per series, print-friendly; access for Super-admin and Approvers ("admins only", PLAN 8 Dec) |
| FR-16 Organiser area | ✅ | `/manage/`: own events, drafts, approvals queue, payments; see G1 for ticket types |
| FR-17 Approval flow | ✅ | draft → pending → published / rejected with reason; emails on each change; published edits audited |
| FR-18 Search | ✅ | Events, accepted projects, publicly shown sponsors; every word must match |

## Career Week (CW)

| ID | Status | Notes |
|---|---|---|
| CW-01 Series page | ✅ | Two-step timeline, sponsorship and contribution bars (each can be hidden in Site settings) |
| CW-02 Up next | ✅ | `get_up_next` tested at each date boundary; elections excluded on Home |
| CW-03 Fair | ✅ | Projects by programme, pitching schedule, exhibitors teaser, project pages |
| CW-04 Dinner | ✅ | Categories, nominees once published, winners, "Pitched at the Career Fair" links |
| CW-05 Sub-nav | ✅ | |
| CW-06 Action bar | ✅ | Sticky on mobile, header buttons on desktop; Buy ticket goes to the next event on sale |
| CW-07 Get involved | ✅ | |
| CW-08 Project submission | ✅ | Signed-in students; organiser acceptance required |
| CW-09 Sponsor logos | ✅ | Gold on all pages; Platinum and Silver on their allocated events |
| CW-10 Recap | ✅ | Winners, gallery, thank-yous, "See you next year" |

## Football (FT)

| ID | Status | Notes |
|---|---|---|
| FT-01 Tournament page | ✅ | Format per tournament, rules, sponsors, Up next match |
| FT-02 Team registration | ✅ | Captain, squad, organiser approval; squad limits and deadline per tournament |
| FT-03 Fixtures | ✅ | By date and by team |
| FT-04 Live scores | ✅ | Statuses; HTMX polls every 30 s while live, plus a refresh link without JS |
| FT-05 Goals and cards | ✅ | |
| FT-06 League table | ✅ | 3/1/0; points, GD, GF, head-to-head; only full-time counts (PLAN Q9) |
| FT-07 Bracket | ✅ | Progression including penalties and third place |
| FT-08 Top scorers and discipline | ✅ | |
| FT-09 Champion, awards, gallery | ✅ | Gallery uploaded by the tournament's organisers |
| FT-10 Share cards | ✅ | WhatsApp text "Final score: A 2–1 B" |

## CoCIS Decides (EL)

| ID | Status | Notes |
|---|---|---|
| EL-01 Timeline, rules, contacts | ◐ ⇄ | Polling day is an event; how and where to vote, who can vote, commission contact; debates as linked events. No multi-stage timeline (G12) |
| EL-02 Positions | ✅ ⇄ | Positions with candidate names |
| EL-03 Candidate profiles | ✗ ⇄ | Removed by decision (G12) |
| EL-04 Neutrality | ✅ | Random order on every load, identical lists, no sponsors, never featured on Home |
| EL-05 Compare | ✗ ⇄ | Removed by decision (G12) |
| EL-06 Debates | ✅ ⇄ | Debate events in the same series, linked from the elections page |
| EL-07 Official results | ⇄ | A link to the electoral commission's published results instead of results on the site (G12) |
| EL-08 Archive | ✅ | `/decides/` lists past elections with their results links |
| EL-09 Online voting | ✗ | Out of scope (spec) |

## Payments, tickets and check-in (§8)

| Item | Status | Notes |
|---|---|---|
| Provider protocol, ManualProvider default | ✅ | |
| Flutterwave adapter | ◐ | G5, G6 |
| Paid only after verify / signed webhook; idempotent | ✅ | Amount and currency checked; replays ignored |
| 15-minute stock hold, no overselling | ✅ | `select_for_update`, tested with threads on PostgreSQL; manual orders hold longer (PLAN Q3) |
| E-tickets: code, QR, HTML email + PDF, `/tickets/<code>/` | ✅ | |
| Contributions from paid tickets | ✅ | |
| Donations | ✅ | Presets and minimum from settings; anonymous option; donor wall shows non-anonymous only |
| Sponsorship invoicing | ✅ | Enquiry emails the committee; Treasurer records payments |
| Check-in | ✅ | QR + manual code; green / amber / red |
| Refunds | ◐ | G7 |

## Non-functional (NFR)

| ID | Status | Notes |
|---|---|---|
| NFR-01 Mobile-first 360 px | ✅ | Checked by screenshots during the build |
| NFR-02 < 500 KB, WebP / srcset / lazy, Lighthouse ≥ 85 | ◐ | Weight budget tested on Home and event pages; WebP renditions with srcset; Lighthouse not automated (G3) |
| NFR-03 WCAG 2.1 AA, alt text | ◐ | Alt text required on every upload; automated checks (G4) |
| NFR-04 DPPA 2019 | ◐ | Minimal fields, privacy page, consent on every public personal-data form (tested); retention manual (G2) |
| NFR-05 Security | ✅ | HTTPS / HSTS, secure cookies, CSRF, rate limits on login and every public form and search, webhook signatures, image-only uploads < 5 MB, `check --deploy` passes in CI; HSTS preload deferred (G9) |
| NFR-06 Backups, outbox | ◐ | Daily dumps kept 14 days, `make restore-check` tested; outbox with retry and backoff; off-site copy manual (G8) |
| NFR-07 Neutral branding | ✅ | Branding is a setting; the seed turns on the Makerere theme for the demo (G10) |
| NFR-08 Docs, types, onboarding | ✅ | README, HANDOVER.md, PLAN.md, this file; type hints; business logic in Python, not templates |

## Out of scope (spec)

Native app, SMS reminders, multi-language, online voting.
