# Treasurer role: build plan

Status: **draft, waiting for approval.** No code is written until the questions in §7 are answered.

The Treasurer already exists in part. This plan builds on what is there:
- the "Treasurer" group, which implies Organiser;
- manual orders and offline payments;
- the installment reveal with payment notices and reminders;
- contributions vs target, refunds, and payments/donations CSVs.

It reuses those pieces rather than starting again. Where the brief and the current code differ, the difference is listed in §6 and §7.

Note: the brief cites CLAUDE.md §8A, but CLAUDE.md has no §8A. This plan works from §4, §5, §8 and §9.

---

## 1. Already built (reused, extended where marked)

| Brief item | What exists today | Change |
|---|---|---|
| Record offline payments (3) | `payments.services.record_offline_payment`; `OfflinePayment(order / donation / roster_entry, amount_ugx, method cash/bank/momo, recorded_by, note)`; installment orders update the balance, reveal and receipt, and issue the QR at 100% | Add `reference`, `received_on` (date); minimum and overpayment rules; reversals; second approval |
| Manual orders (4) | Manual orders stay pending until an offline payment marks them paid | Moves to the new form, same behaviour |
| Payment notices | Buyers report MoMo/bank payments, the Treasurer confirms or rejects (`/manage/payments/`) | Shown in the finance dashboard and the payments list |
| Contribution progress (1) | `tickets.contributions.summary`: online + roster offline + installments in progress, against `Event.contribution_target_ugx` | Already counts every confirmed installment as soon as it's recorded; kept |
| Reminders (6) | `InstallmentReminder(order, kind)` unique per kind: deposit, due-14/7/3/1 days, overdue, 30-day nudge | Becomes `ReminderLog` (§2) with manual sends and quiet hours |
| Sponsorships (5) | `Sponsorship(sponsor, series, tier, amount_ugx, in_kind_description, status enquiry/pledged/paid/cancelled)` with Treasurer-only edit pages | Add payments against a sponsorship (§2) |
| Exports (8) | `payments.csv`, `donations.csv`, attendee CSVs | Add installments, sponsorships and contribution summary; UGX as integers, times in EAT |
| Refunds | `refund_order` marks an order refunded and voids its tickets | Kept; a refund also writes a reversing entry (§2) |
| AuditLog | Every payment, role and status change is audited by signal | Every new model is audited too; before/after values on changes |

## 2. Data model changes

All money is `PositiveBigIntegerField` UGX. There are no floats. Every model has `created_at` and `updated_at`.

```
OfflinePayment  (existing) + reference CharField(100, blank)       # receipt / MoMo / bank ref
                           + received_on DateField                  # not in the future
                           + status [pending_approval|counted|reversed]  default counted
                           + approved_by FK User?, approved_at?     # second approver (§4)
                           + reverses OneToOne self?, reason Text   # reversing entry
                           + sponsorship FK Sponsorship?            # sponsorship payments
                           CHECK: exactly one of order/donation/roster_entry/sponsorship
                           CHECK: reverses → reason not blank
TicketType      (existing) + min_installment_ugx PositiveBigInt(default 0)
ReminderLog     (renames InstallmentReminder; data migrated)
                order FK, kind [deposit|due-Nd|overdue|nudge-K|manual], sent_at, sent_by FK User?,
                UNIQUE(order, kind) for automatic kinds; manual: at most one per order per day
                (UNIQUE(order, kind, sent_on) with sent_on = EAT date)
FinanceSettings (singleton, in SiteSettings): second_approval_threshold_ugx (default 500_000),
                quiet_hours_start 21:00, quiet_hours_end 07:00
SeriesTreasurer (only if §7 Q2 says per series): series FK, user FK, unique together
```

**Reversals.** Payments are never deleted, and the delete action is removed from the Django admin for these models. A correction is a new `OfflinePayment` row that points to the original (`reverses`) and has a required `reason`. Totals count the original minus its reversal. Amounts stay positive integers.

**Counting rule.** Only payments with status `counted` count. A `pending_approval` payment shows in lists as "Waiting for second approval" but doesn't change balances, reveal stages, contributions or tickets until it's confirmed.

## 3. URLs and pages (all under the admin address)

| URL | Page |
|---|---|
| `/manage/finance/<series>/` | Finance dashboard: tickets sold, collected (online + offline), outstanding balances, donations, sponsorship pledged vs paid; Dinner contribution bar vs UGX 28,000,000; sponsorship bar vs UGX 41,790,500 split by tier; payments waiting for confirmation or second approval |
| `/manage/finance/<series>/payments/` | One list of online payments, offline payments, installments and donations. Filters: date range, event, ticket type, method, status. Search: name, phone, email, order ref |
| `/manage/finance/<series>/payments/new/` | Record an offline payment: order **or** donation **or** sponsorship, amount, method, reference, date, note |
| `/manage/finance/<series>/payments/<id>/reverse/` | Reversing entry with a required reason |
| `/manage/finance/<series>/payments/<id>/approve/` | Second approval (POST) |
| `/manage/finance/<series>/instalments/` | Tracker: holder, phone, ticket type, price, paid, balance, %, last payment, days to clear-by, reminders sent. Filters: not started / partial / cleared / overdue. Bulk "Send reminder" |
| `/manage/finance/<series>/sponsorships/` | Pledges and payments per sponsorship, progress by tier |
| `/manage/finance/<series>/export/<kind>.csv` | kind = payments, instalments, donations, sponsorships, contributions |
| `/manage/checkin/<event>/` (existing) | + door payments: look up by name or phone → balance → record payment → check in |

`/manage/payments/` stays and redirects to the featured series' finance dashboard. The sidebar's "The Dinner" and "Other money" groups become one "Finance" group.

## 4. Rules

- **Minimum and overpayment.** An amount must be at least `ticket_type.min_installment_ugx` (summed over the order's lines), unless it clears the balance exactly. It must never exceed the balance. Both are checked in the service, not only the form, inside `select_for_update` on the order.
- **Second approval.** An offline payment above `second_approval_threshold_ugx` is saved as `pending_approval`. A *different* Treasurer, or the Super-admin (see Q3), confirms it. The recorder can't approve their own payment.
- **Quiet hours (21:00–07:00 EAT).** Bulk and automatic reminders found inside quiet hours are queued with `send_after` set to 07:00 EAT in the email outbox, not sent at once. The decision is made in a pure function `next_allowed_send(now)` that tests cover directly.
- **Overdue copies.** Every overdue notice is also sent to all Treasurers, as one email per notice to the Treasurer list (no BCC of buyers to each other).
- **Daily summary.** The `send_treasurer_summary` command runs daily at 07:00 EAT and is idempotent per day through a `ReminderLog`-style claim row. It reports yesterday's collections, the total outstanding and newly overdue tickets.
- **Audit.** Every create or change to a payment, installment, sponsorship or order status is written to AuditLog with actor, action, object and before/after values.
- **Privacy (DPPA 2019).** Treasurer pages show name, phone, email, order ref and amounts only, with no reg-number history or RSVP data beyond what collection needs. CSVs carry the same fields.

## 5. Permissions (deny by default)

| Action | Treasurer | Organiser (not Treasurer) | Approver | Super-admin |
|---|---|---|---|---|
| Finance pages, payments list, tracker, exports | ✅ | ❌ | ❌ | see Q3 |
| Record / reverse offline payment | ✅ | ❌ | ❌ | see Q3 |
| Second approval | ✅ (not own) | ❌ | ❌ | see Q3 |
| Door payment at check-in | ✅ | ❌ (check-in only) | ❌ | see Q3 |
| Publish / approve events | ❌ | ❌ | ✅ | ✅ |
| Change roles or site settings | ❌ | ❌ | ❌ | ✅ |
| Election results | ❌ | ❌ | ❌ | Election Officer only |
| Delete payments | ❌ (nobody) | ❌ | ❌ | ❌ (admin delete removed) |

## 6. Tests (pytest)

- **Permission matrix:** the table in §5, row by row, by URL and by service call.
- **Offline payment counts like online:** balance, reveal stage, contribution total and receipt email are updated; the QR exists only at 100%.
- **Money rules:** minimum vs clearing payment; overpayment refused; reversal restores the balance and needs a reason; above the threshold → pending, not counted, the recorder can't self-approve, a second approver counts it.
- **Bulk reminders:** logged as `manual`; a second click the same day doesn't duplicate; at 22:00 EAT they're queued for 07:00.
- **CSV totals:** each export's sum equals the dashboard figure (parsed back from the CSV).
- **360 px:** the finance pages render with no horizontal page overflow (layout test plus a screenshot check).

## 7. Questions before I start

1. **Who approves big payments?** By your earlier decision there is only **one** Treasurer account, and the Super-admin was barred from all money pages. With one Treasurer, every payment over UGX 500,000 would wait for ever. Options: (a) let the Super-admin *confirm* large payments only, without other money pages; (b) create a second Treasurer account; (c) a higher threshold. **I recommend (a).**
2. **"More than one Treasurer per series":** should a Treasurer handle **all** series (today's global group), or be assigned **per series** (e.g. Career Week only, not Football)? **I recommend global** for now: simpler, and the brief's limits work without per-series rules.
3. **Super-admin and money** (follows from Q1): keep them out of finance pages apart from the second approval?
4. **Minimum installment value:** what should the seeded minimum be for Single / Couple / Alumni? I'd default it to the current deposit (20,000 / 50,000 / 60,000) unless you give other numbers.
5. **Railway cron:** the reminders, outbox and daily summary need scheduled jobs. On Railway that's a separate cron service. I'll document it now and set it up in the deployment step. OK?

## 8. Risks

- **Renaming `InstallmentReminder` to `ReminderLog`:** a data migration. It is tested on a copy of the dev database before running for real.
- **Changing what counts:** existing seeded offline payments are migrated as `counted`, so today's totals don't move. A test pins the before and after totals.
- **Door payments on weak connections:** HTMX partial, kept small; the form still works without JavaScript.
- **Scope:** this is a large piece of work, about the size of one milestone. I'd build it in this order: model → services and tests → pages → exports → email jobs, committing after each step.

## 9. Decisions and what changed while building (Dec 2026)

Answers (you said "go with your recommendations"): Q1 (a) the Super-admin may give the second approval but sees no other money pages; Q2 Treasurers are global; Q3 yes; Q4 minimum = deposit (20,000 / 50,000 / 60,000); Q5 cron documented in the README, set up at deployment.

Differences from the plan above:
- **A paid order or donation is refunded, not reversed.** A reversal would leave a valid ticket (or a receipt) out there with no money behind it. Reversals are for part-payments and sponsorship payments; fully paid orders use the existing refund on the order page.
- **`/manage/payments/` stays.** Confirming "I've paid" notices and refunds live there; in the menu it is now "Orders & notices" under The Dinner. The new finance pages are the Treasurer's main place.
- **Deposit reminders ignore quiet hours.** They are about a hold that expires in minutes; every other reminder waits until 07:00 EAT.
- **The daily summary is sent by `send_reminders`** (already every 15 minutes) from 07:00 EAT, at most once a day (a `FinanceDigest` row per day), instead of a new cron job.
- **Django admin:** payments stay read-only there; nobody can add, edit or delete them.
