"""Ticket purchase, issuing, check-in and refunds (spec §8). All money and stock rules live here."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from django.db import transaction
from django.utils import timezone

from core.audit import audit
from core.emails import queue_email
from core.models import SiteSettings
from events.models import Event

from .models import ContributionRoster, Order, OrderLine, Ticket, TicketType


class PurchaseError(Exception):
    pass


@dataclass(frozen=True)
class LineRequest:
    ticket_type_id: int
    holder_name: str
    reg_number: str = ""
    guest_name: str = ""


def types_on_sale(event: Event, now=None) -> list[TicketType]:
    now = now or timezone.now()
    return [t for t in event.ticket_types.select_related("event") if t.on_sale(now)]


def hold_duration(provider_is_online: bool) -> timedelta:
    """15 minutes for online gateways; 72 hours for manual payment (PLAN.md Q3). Settings."""
    s = SiteSettings.load()
    if provider_is_online:
        return timedelta(minutes=s.gateway_order_hold_minutes)
    return timedelta(hours=s.manual_order_hold_hours)


def _normalise_reg(reg: str) -> str:
    return re.sub(r"\s+", "", reg or "").upper()


def _check_reg_numbers(
    event: Event, types: dict[int, TicketType], lines: list[LineRequest], now
) -> None:
    """Q6: a reg. number is required where the type needs it; it must be on the roster if one
    exists; and one such ticket per reg. number (across paid and held orders)."""
    roster = {
        _normalise_reg(r)
        for r in ContributionRoster.objects.filter(event=event).values_list("reg_number", flat=True)
    }
    seen: set[str] = set()
    for line in lines:
        tt = types[line.ticket_type_id]
        if not tt.requires_reg_number:
            continue
        reg = _normalise_reg(line.reg_number)
        if not reg:
            raise PurchaseError(f"{tt.name} tickets need a registration number for each holder.")
        if roster and reg not in roster:
            raise PurchaseError(
                f"{line.reg_number} isn't on the {tt.name} list. Contact the Treasurer."
            )
        if reg in seen:
            raise PurchaseError(f"Registration number {line.reg_number} appears twice.")
        seen.add(reg)
        taken = OrderLine.objects.filter(
            ticket_type__event=event, ticket_type__requires_reg_number=True, reg_number__iexact=reg
        ).filter(Order.holding_stock_q(now, prefix="order__"))
        if taken.exists():
            raise PurchaseError(
                f"A ticket for {line.reg_number} has already been bought or is being paid for."
            )


@transaction.atomic
def create_order(
    event: Event,
    buyer: dict[str, str],
    lines: list[LineRequest],
    *,
    provider_name: str,
    provider_is_online: bool,
    installments: bool = False,
) -> Order:
    """Reserve stock and create a pending order. Locks the ticket-type rows (select_for_update)
    so concurrent buyers can't oversell. Free orders are confirmed at once. With installments,
    payments are recorded by the Treasurer (manual), whatever the online provider."""
    if not lines:
        raise PurchaseError("Choose at least one ticket.")
    now = timezone.now()
    type_ids = sorted({line.ticket_type_id for line in lines})
    # Lock in a fixed order to avoid deadlocks between concurrent orders.
    types = {
        t.pk: t
        for t in TicketType.objects.select_for_update()
        .filter(pk__in=type_ids, event=event)
        .order_by("pk")
    }
    if len(types) != len(type_ids):
        raise PurchaseError("That ticket type isn't available.")
    for tt in types.values():
        tt.event = event
        if not tt.on_sale(now):
            raise PurchaseError(f"{tt.name} tickets aren't on sale.")
        wanted = sum(1 for line in lines if line.ticket_type_id == tt.pk)
        if wanted > tt.max_per_order:
            raise PurchaseError(
                f"You can buy up to {tt.max_per_order} {tt.name} tickets per order."
            )
        remaining = tt.remaining(now)
        if remaining is not None and wanted > remaining:
            raise PurchaseError(
                f"Only {remaining} {tt.name} ticket{'s' if remaining != 1 else ''} left."
                if remaining
                else f"{tt.name} tickets are sold out."
            )
    for line in lines:
        if not line.holder_name.strip():
            raise PurchaseError("Enter a name for every ticket holder.")
        if types[line.ticket_type_id].admits == 2 and not line.guest_name.strip():
            raise PurchaseError(
                f"{types[line.ticket_type_id].name} tickets admit two people: enter both names."
            )
    if installments:
        not_allowed = [t.name for t in types.values() if not t.allows_installments]
        if not_allowed:
            raise PurchaseError(f"{', '.join(not_allowed)} tickets can't be paid in installments.")
        provider_name, provider_is_online = "manual", False
    _check_reg_numbers(event, types, lines, now)

    total = sum(types[line.ticket_type_id].price_ugx for line in lines)
    order = Order.objects.create(
        event=event,
        buyer_name=buyer["name"].strip(),
        email=buyer["email"].strip().lower(),
        phone=buyer["phone"].strip(),
        total_ugx=total,
        provider="free" if total == 0 else provider_name,
        expires_at=now + hold_duration(provider_is_online),
        pay_in_installments=installments,
        deposit_ugx=(
            sum(types[line.ticket_type_id].installment_deposit_ugx or 0 for line in lines)
            if installments
            else 0
        ),
        balance_due_at=(
            min(t.balance_due_at for t in types.values() if t.balance_due_at)
            if installments
            else None
        ),
    )
    OrderLine.objects.bulk_create(
        OrderLine(
            order=order,
            ticket_type=types[line.ticket_type_id],
            holder_name=line.holder_name.strip(),
            guest_name=(line.guest_name.strip() if types[line.ticket_type_id].admits == 2 else ""),
            reg_number=_normalise_reg(line.reg_number),
            unit_price_ugx=types[line.ticket_type_id].price_ugx,
        )
        for line in lines
    )
    if total == 0:
        mark_order_paid(order, actor=None, reason="free order")
        order.refresh_from_db()
    return order


@transaction.atomic
def mark_order_paid(order: Order, *, actor: Any, reason: str, provider_ref: str = "") -> bool:
    """Idempotent: returns False if the order was already paid. Issues one ticket per line."""
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.status == Order.Status.PAID:
        return False
    if order.status not in (Order.Status.PENDING, Order.Status.FAILED, Order.Status.CANCELLED):
        raise PurchaseError(f"Order {order.reference} is {order.get_status_display().lower()}.")
    late = order.status != Order.Status.PENDING or order.expires_at <= timezone.now()
    old_status = order.status
    order.status = Order.Status.PAID
    order.paid_at = timezone.now()
    if provider_ref:
        order.provider_ref = provider_ref
    order.save(update_fields=["status", "paid_at", "provider_ref", "updated_at"])
    issued = issue_tickets(order)
    audit(
        actor,
        "order.paid",
        order,
        changes={
            "status": [old_status, "paid"],
            "reason": reason,
            "amount_ugx": order.total_ugx,
            "tickets": len(issued),
            "after_hold_expired": late,
        },
    )
    send_tickets(order)
    if late:
        # Money arrived after the hold lapsed: honour it, but tell the Treasurer (possible oversell).
        _warn_treasurer_late_payment(order)
    return True


def issue_tickets(order: Order) -> list[Ticket]:
    issued = []
    for line in order.lines.select_related("ticket_type").filter(ticket__isnull=True):
        issued.append(
            Ticket.objects.create(
                line=line,
                order=order,
                ticket_type=line.ticket_type,
                holder_name=line.holder_name,
                guest_name=line.guest_name,
                reg_number=line.reg_number,
            )
        )
    return issued


def send_tickets(order: Order) -> None:
    from .pdf import tickets_pdf

    tickets = list(order.tickets.select_related("ticket_type__event"))
    if not tickets:
        return
    queue_email(
        order.email,
        f"Your tickets: {order.event.title} ({order.reference})",
        "tickets/emails/tickets",
        {"order": order, "tickets": tickets},
        attachments=[(f"tickets-{order.reference}.pdf", tickets_pdf(tickets), "application/pdf")],
    )


def _warn_treasurer_late_payment(order: Order) -> None:
    from sponsors.services import committee_emails

    queue_email(
        committee_emails(),
        f"Payment received after the hold expired: {order.reference}",
        "tickets/emails/late_payment",
        {"order": order},
    )


@transaction.atomic
def refund_order(order: Order, actor: Any, note: str = "") -> None:
    """PLAN.md Q7: mark refunded and void its tickets. Money is returned outside the site.
    Also releases the seat of an installment order that has part-payments (e.g. balance
    overdue)."""
    order = Order.objects.select_for_update().get(pk=order.pk)
    part_paid = (
        order.status == Order.Status.PENDING
        and order.pay_in_installments
        and order.offline_payments.counted().exists()
    )
    if order.status != Order.Status.PAID and not part_paid:
        raise PurchaseError("Only paid orders, or part-paid installment orders, can be refunded.")
    old_status = order.status
    order.status = Order.Status.REFUNDED
    order.status_note = note[:255]
    order.save(update_fields=["status", "status_note", "updated_at"])
    voided = order.tickets.update(is_void=True)
    audit(
        actor,
        "order.refunded",
        order,
        changes={"status": [old_status, "refunded"], "note": note, "tickets_voided": voided},
    )


def expire_orders(now=None) -> int:
    """Cancel pending orders whose hold has lapsed. Stock is already free; this tidies status.
    Orders with any money recorded against them (installments) are left for the Treasurer."""
    now = now or timezone.now()
    return (
        Order.objects.filter(status=Order.Status.PENDING, expires_at__lte=now)
        .filter(deposit_paid_at__isnull=True, offline_payments__isnull=True)
        .update(status=Order.Status.CANCELLED, status_note="Expired before payment", updated_at=now)
    )


# --- Check-in --------------------------------------------------------------------------------

CODE_RE = re.compile(r"([23456789A-HJKMNP-Z]{10})/?$", re.IGNORECASE)


@dataclass(frozen=True)
class CheckInResult:
    state: str  # valid | duplicate | invalid
    message: str
    ticket: Ticket | None = None


def extract_code(raw: str) -> str:
    """Accepts a bare code or the ticket URL from the QR code."""
    raw = (raw or "").strip().rstrip("/")
    match = CODE_RE.search(raw.replace(" ", "").replace("-", ""))
    return match.group(1).upper() if match else ""


@transaction.atomic
def check_in(event: Event, raw_code: str, user: Any) -> CheckInResult:
    code = extract_code(raw_code)
    if not code:
        return CheckInResult("invalid", "That isn't a ticket code.")
    ticket = (
        Ticket.objects.select_for_update()
        .select_related("ticket_type__event", "order")
        .filter(code=code)
        .first()
    )
    if ticket is None:
        return CheckInResult("invalid", "No ticket has this code.")
    if ticket.ticket_type.event_id != event.pk:
        return CheckInResult(
            "invalid", f"This ticket is for {ticket.ticket_type.event.title}.", ticket
        )
    if ticket.is_void or ticket.order.status != Order.Status.PAID:
        return CheckInResult("invalid", "This ticket was cancelled or refunded.", ticket)
    if ticket.checked_in_at:
        local = timezone.localtime(ticket.checked_in_at)
        return CheckInResult(
            "duplicate", f"Already checked in at {local:%H:%M} on {local:%a %d %b}.", ticket
        )
    ticket.checked_in_at = timezone.now()
    ticket.checked_in_by = user
    ticket.save(update_fields=["checked_in_at", "checked_in_by", "updated_at"])
    return CheckInResult("valid", "Welcome!", ticket)
