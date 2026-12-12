# Ticketing: Custospark Events

Tickets for paid events, including the CoCIS Dinner, are sold on **Custospark Events**
(events.custospark.com). The committee decided on 12 December 2026 that **everything about
tickets and money stays on Custospark**: prices, payments, instalments, refunds, buyer lists,
sales reports and door check-in. This site sells nothing and stores no buyer or payment data.

## How it fits together

```
 Visitor ── Reserve your seat / Buy ticket ──▶ Custospark event page ──▶ pays, gets ticket
                    ▲
 Super-admin ── Manage → Ticketing ── pastes the Custospark page address for the event

 Committee treasurer ──▶ Custospark dashboard (sales, money, instalments, exports, check-in)
```

## Setting a ticket page

1. Create the event and its ticket types on Custospark Events.
2. Copy the public page address, e.g.
   `https://events.custospark.com/events/cocis/cocis-class-of-2027-finalists-dinner`.
3. Sign in as Super-admin → **Manage → Ticketing** → the event → paste the address → Save.
4. Every ticket button for that event now opens it: the Home spotlight ("Grab your ticket" /
   "Reserve your seat"), the Dinner page, the event page and the Career Week action bar.

Until an address is set, a paid event shows "Tickets coming soon". "Switch the ticket buttons off"
on the same page removes the link.

## Settings

| Variable | Use |
|---|---|
| `TICKETING_PARTNER_NAME` | Name shown in ticket notes and the privacy page, e.g. `Custospark Events` |
| `TICKETING_EMBED_ORIGINS` | Only if a partner ever offers an embeddable module: allowed https origins |

No API key is needed: the site never calls Custospark.

## Personal data (Uganda DPPA 2019)

Buyers give their details to Custospark, under Custospark's own privacy terms; the privacy
notice says so. This site keeps only RSVPs for free events.

## History

- Dec 2026: our own ticket checkout (`tickets/`) was retired for the partner.
- 10–11 Dec 2026: an API sync, instalment records and a Treasurer money area were built.
- 12 Dec 2026: all of that, donations, the progress bars and the Treasurer role were removed
  (user decision). The `payments/` and `tickets/` apps stay installed only so their migrations,
  which drop the old tables, keep running on existing databases.
