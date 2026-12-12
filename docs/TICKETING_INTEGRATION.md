# Ticketing partner integration: Custospark Events

From December 2026 all tickets are sold by **Custospark Events** (decision 2026-12-12), starting
with the CoCIS Dinner. Their API is documented at <https://events.custospark.com/developers>.

How it fits together:

1. **Buying.** Every "Reserve your seat" / "Buy ticket" button opens the Dinner's page on
   events.custospark.com. Buyers pay there (MTN, Airtel, EezzyMoney, Visa) and Custospark emails
   their QR tickets. The buyer pays Custospark's processing fee on top (fee bearer CUSTOMER, set
   on the event in Custospark's dashboard).
2. **Sales come back to us.** Custospark has no webhooks. `python manage.py sync_ticketing`
   reads `GET /orders?event_slug=...` with our API key and stores each order as a sale
   (`ticketing/sync.py`). It runs every 15 minutes (`scripts/cron-loop.sh`); the sales page has
   a **Sync now** button.
3. **Instalments.** Custospark only takes full payments. Buyers paying in parts pay the
   committee directly; the Treasurer records them at Ticket sales › **Record an instalment
   buyer**, then each payment on the buyer's page. They count like any other sale.

## Automatic connection

Putting a key on Railway is all it takes (`ticketing/autoconnect.py`, run before every sync):
the site asks Custospark which organisation the key belongs to, finds its Dinner event, and the
first time it connects to it sets the date and time from our Dinner, makes the buyer pay the fee
(`CUSTOSPARK_FEE_BEARER`) and adds any missing ticket type from `DINNER_TICKET_TYPES` (existing
prices are never changed). The Reserve your seat buttons open the event's Custospark page only
with a **LIVE** key and a **PUBLISHED** event. Every step is in the activity log.

## Setting it up

| Step | Who | Where |
|---|---|---|
| Create the Dinner and its ticket types (Single, Couple, Alumni) on Custospark | Treasurer | Custospark dashboard |
| Test first: a test account gives test keys (`csp_test_...`); payments are real but capped at UGX 500 to 100,000 | Treasurer | events.custospark.com/signup › Settings › API keys |
| Put the key in Railway as `CUSTOSPARK_API_KEY`, never in chat or email | Super-admin | Railway › web › Variables |
| Set `TICKETING_PARTNER_NAME=Custospark Events` | Super-admin | Railway › web › Variables |
| Connect: the event's Custospark slug and its page address | Treasurer | Manage › Ticketing › the Dinner › Connect |
| Press **Sync now** and check the sales | Treasurer | Manage › Ticketing › Sales |
| For launch: get the live key after Custospark verifies the organisation, swap it into `CUSTOSPARK_API_KEY` | Super-admin | Railway |

## How orders are stored

| Custospark | Our sale |
|---|---|
| `reference` (CSE-...) | Sale ID |
| `status` PENDING / PAID / REFUNDED | Not paid yet / Paid in full / Refunded |
| `status` CANCELLED / EXPIRED | Cancelled; an order we never listed is skipped (an abandoned checkout) |
| `subtotal` minus `organizer_processing_fee` | Total due to the committee; counts once PAID |
| `buyer_processing_fee` | Fee, shown apart, never in the contribution |
| `items[].ticket_type_id` + the event's ticket types | Ticket type name, quantity |
| `buyer_name`, `buyer_email`, `buyer_phone` | Buyer |
| `is_test` / `mode: TEST` | TEST tag. Counted only while the key is a test key |

Money arrives as decimal strings ("105000.00") and is stored as whole UGX. The sync never
changes a sale the Treasurer recorded (instalments).

## The generic webhook (not used by Custospark)

The signed webhook below stays in the code for a future partner that pushes sales. With
`TICKETING_WEBHOOK_SECRET` unset it refuses everything (503).

### Showing a partner's module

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

### Webhook: sales sent to us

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

### Events feed

```
GET https://<our-site>/api/events/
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
