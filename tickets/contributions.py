"""FR-08: contribution totals = paid contribution tickets (online or confirmed offline orders)
+ offline payments recorded against roster entries. Order-linked offline payments are counted
through the order's tickets, never twice."""

from __future__ import annotations

from dataclasses import dataclass

from django.db.models import Sum

from events.models import Event

from .models import ContributionRoster, online_contributions_total, paid_contribution_lines


@dataclass(frozen=True)
class RosterRow:
    entry: ContributionRoster
    paid_tickets_ugx: int
    paid_offline_ugx: int

    @property
    def total(self) -> int:
        return self.paid_tickets_ugx + self.paid_offline_ugx

    @property
    def status(self) -> str:
        expected = self.entry.expected_ugx
        if expected is None:
            return "paid" if self.total else "unpaid"
        if self.total >= expected:
            return "paid"
        return "partial" if self.total else "unpaid"


@dataclass(frozen=True)
class ContributionSummary:
    event: Event
    target: int
    online: int
    offline: int
    rows: list[RosterRow]
    installments: int = 0

    @property
    def collected(self) -> int:
        return self.online + self.offline + self.installments

    @property
    def percent(self) -> int:
        return int(self.collected * 100 / self.target) if self.target else 0

    def count(self, status: str) -> int:
        return sum(1 for r in self.rows if r.status == status)

    @property
    def paid_count(self) -> int:
        return self.count("paid")

    @property
    def partial_count(self) -> int:
        return self.count("partial")

    @property
    def unpaid_count(self) -> int:
        return self.count("unpaid")

    @property
    def bar_percent(self) -> int:
        return min(self.percent, 100)


def offline_roster_total(event: Event) -> int:
    from payments.models import OfflinePayment

    return (
        OfflinePayment.objects.counted()
        .filter(roster_entry__event=event)
        .aggregate(t=Sum("amount_ugx"))["t"]
        or 0
    )


def installments_in_progress(event: Event) -> int:
    """Money received on contribution-ticket orders being paid in installments. Once an order is
    fully paid its tickets count instead (paid_contribution_lines), so nothing is counted twice."""
    from payments.models import OfflinePayment

    from .models import Order

    orders = Order.objects.filter(
        event=event,
        status=Order.Status.PENDING,
        pay_in_installments=True,
        lines__ticket_type__counts_toward_contribution=True,
    ).values("pk")
    return OfflinePayment.objects.counted().filter(order__in=orders).total()


def collected(event: Event) -> int:
    return (
        online_contributions_total(event)
        + offline_roster_total(event)
        + installments_in_progress(event)
    )


def summary(event: Event) -> ContributionSummary:
    from payments.models import OfflinePayment

    tickets_by_reg: dict[str, int] = {}
    for reg, price in paid_contribution_lines(event).values_list("reg_number", "unit_price_ugx"):
        tickets_by_reg[reg.upper()] = tickets_by_reg.get(reg.upper(), 0) + price
    offline_by_entry: dict[int, int] = {}
    for entry_id, amount in (
        OfflinePayment.objects.counted()
        .filter(roster_entry__event=event)
        .values_list("roster_entry_id", "amount_ugx")
    ):
        offline_by_entry[entry_id] = offline_by_entry.get(entry_id, 0) + amount
    rows = [
        RosterRow(
            entry,
            tickets_by_reg.get(entry.reg_number.upper(), 0),
            offline_by_entry.get(entry.pk, 0),
        )
        for entry in ContributionRoster.objects.filter(event=event)
    ]
    rows.sort(key=lambda r: ({"unpaid": 0, "partial": 1, "paid": 2}[r.status], r.entry.full_name))
    return ContributionSummary(
        event=event,
        target=event.contribution_target_ugx or 0,
        online=online_contributions_total(event),
        offline=offline_roster_total(event),
        rows=rows,
        installments=installments_in_progress(event),
    )
