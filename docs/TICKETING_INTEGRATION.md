# Ticketing partner integration

From December 2026 our partner sells all tickets, starting with the Finalists' Dinner. Their
ticketing module is already built. This site does three things:

1. It **shows their module** on our event pages (an iframe or their script) in a space kept for it.
2. It **receives their sales** through a signed webhook, so the Treasurer sees ticket money and
   the class contribution without logging in somewhere else.
3. It **publishes the events** they sell through a small public JSON feed.

The site no longer sells tickets, holds stock, takes ticket payments or checks guests in at the
door. All of that is the partner's job. We still take RSVPs for free events and donations for a
series. Sponsorships are still invoiced and recorded by the Treasurer.

## What we need from the partner

| Item | Example | Where it goes |
|---|---|---|
| The origin their module loads from | `https://tickets.partner.example` | `TICKETING_EMBED_ORIGINS` (env) |
| Their name, for the "coming soon" note | `Partner Tickets Ltd` | `TICKETING_PARTNER_NAME` (env) |
| One embed address per event | `https://tickets.partner.example/embed/EVT-123` | Ticketing › Connect |
| Embed type: a page in a frame, or a script | iframe / script | Ticketing › Connect |
| Their ID for each event | `EVT-123` | Ticketing › Connect |
| Optional: their full ticket page | `https://tickets.partner.example/e/EVT-123` | Ticketing › Connect |
| Names of the ticket types that count toward the class contribution | `Finalist, Single` | Ticketing › Connect |
| Webhook support (contract below) | | They call us |

We give them one shared secret for signing webhooks (`TICKETING_WEBHOOK_SECRET`). Send it over
a private channel, never by email in plain text. Change it if it leaks.

## 1. Showing their module

The Super-admin or the Treasurer opens **Manage › Ticketing**, chooses the event, then
**Connect**. They fill in the fields from the table above. Until an embed address is saved, the
event page shows "Tickets coming soon".

- **iframe**: we load `embed_url` in a sandboxed frame
  (`allow-scripts allow-forms allow-same-origin allow-popups allow-popups-to-escape-sandbox
  allow-top-navigation-by-user-activation`, `allow="payment"`).
- **script**: we add `<div id="partner-ticketing" data-event-ref="EVT-123"></div>` and then load
  `<script src="embed_url" async>`. Their script draws the module into that div.

The module appears:

- on the event page, under **Tickets** (`/events/<slug>/#tickets`);
- on the Dinner page, under **Get your seat** (`/<series>/dinner/#tickets`);
- behind "Buy ticket" in the Career Week action bar, the home page tile and the hero button. These
  show only once an event has an embed address or a ticket page.

**Security.** The embed address must use https and must come from an origin listed in
`TICKETING_EMBED_ORIGINS`; the form refuses any other address. The Content-Security-Policy
(`frame-src`, `script-src`, `connect-src`, `img-src`, `form-action`) and the Permissions-Policy
`payment=` are built from that same list. With the list empty, no outside frame or script can run.

## 2. Webhook: their sales, sent to us

```
POST https://<our-site>/api/ticketing/webhook/
Content-Type: application/json
X-Ticketing-Timestamp: 1767600000            # unix seconds, within 5 minutes of now
X-Ticketing-Delivery: 7f1c2a90-...           # unique per delivery; we ignore repeats
X-Ticketing-Signature: sha256=<hex>          # HMAC-SHA256(secret, "<timestamp>.<raw body>")
```

```json
{
  "type": "sale.created",
  "sale": {
    "id": "S-10021",
    "event_ref": "EVT-123",
    "status": "partial",
    "ticket_type": "Single",
    "quantity": 1,
    "currency": "UGX",
    "total_ugx": 120000,
    "paid_ugx": 50000,
    "updated_at": "2027-01-05T12:30:00+03:00",
    "buyer": {
      "name": "Full name",
      "email": "buyer@example.com",
      "phone": "07XXXXXXXX",
      "reg_number": "optional"
    }
  }
}
```

| Field | Rule |
|---|---|
| `type` | `sale.created` or `sale.updated` |
| `sale.id` | Their sale ID. It stays the same for every update to that sale |
| `sale.event_ref` | Must match an event connected under Ticketing |
| `sale.status` | `pending`, `partial`, `paid`, `refunded` or `cancelled` |
| `currency` | `UGX` only. Amounts are whole shillings |
| `paid_ugx` | Total received so far on the sale (not just this instalment); at most `total_ugx` |
| `updated_at` | ISO 8601 with a time zone. An older update never overwrites a newer one |
| `buyer` | Optional. Used for the guest list only; see "Personal data" |

**Our replies.** The partner should retry with the same `X-Ticketing-Delivery` on any 5xx
response or timeout.

| Status | Body | Meaning |
|---|---|---|
| 200 | `{"ok": true, "result": "applied"}` | Stored |
| 200 | `{"ok": true, "result": "duplicate"}` | Already had this delivery: nothing changed |
| 200 | `{"ok": true, "result": "stale"}` | A newer update was already stored |
| 400 | `{"ok": false, "error": "..."}` | Bad payload: fix it, don't retry as is |
| 401 | | Missing or bad signature, or a timestamp more than 5 minutes off |
| 409 | | That `sale.id` belongs to another event |
| 422 | | Unknown `event_ref`: connect the event first |
| 503 | | The webhook secret isn't set on our side yet: retry later |

Example signature, as any sender would compute it (Python):

```python
import hashlib, hmac, json, time
body = json.dumps(payload, separators=(",", ":")).encode()
ts = str(int(time.time()))
sig = "sha256=" + hmac.new(SECRET.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
```

Sign the **exact bytes you send**. Do not re-serialise the JSON after signing.

## 3. Events feed: what we publish to them

```
GET https://<our-site>/api/ticketing/events/
```

This returns connected events that are published and have not yet ended. It holds public facts only:
`event_ref`, `slug`, `title`, `starts_at`, `ends_at` (ISO 8601, EAT), `venue`, `url`.

## What the committee sees

- **Manage › Ticketing** (Treasurer, Super-admin): every connected event, the last delivery time
  and the setup form.
- **Ticket sales** for an event (organisers of that event, the Treasurer, the Super-admin): received,
  still owed, seats paid in full, class contribution against the target, every sale filtered by
  status, and a CSV export. Each export is written to the audit log.
- The **Treasurer's overview** and **Finance dashboard** read the same figures. Partner money is
  shown on its own and is never added to the donations and sponsorships recorded here.
- **Attendees** for an event lists the partner's buyers next to RSVPs.

## Personal data (Uganda DPPA 2019)

- We store only what the webhook sends: buyer name, email, phone and optional registration number.
  They are used for the guest list and the Treasurer's follow-up, and nothing else.
- **We do not email ticket buyers.** Event reminders go to RSVPs only. The partner contacts its
  own customers.
- The raw payload is kept for audit, then cleared by `purge_personal_data` with the buyer's
  details. That happens after the event's financial year plus one year, the same rule as RSVPs.
  Amounts and statuses are kept.
- The privacy page names the partner as the processor of ticket payments.

## Testing it locally

```bash
# .env
TICKETING_PARTNER_NAME=Partner Tickets Ltd
TICKETING_EMBED_ORIGINS=https://tickets.partner.example
TICKETING_WEBHOOK_SECRET=<long random string>
```

The tests in `ticketing/tests/test_ticketing.py` cover the signature checks, replays, stale
updates, wrong events, the CSP origins, the embed and who can see the sales.

## What was removed (Dec 2026)

- Our ticket types, orders, instalments, payment notices, e-tickets with QR codes and PDFs, and
  door check-in, together with their pages, emails and the `expire_orders` job.
- The `tickets` app stays installed only so its migrations can drop the old tables on existing
  databases.
- `qrcode` and `reportlab` are no longer dependencies.
