"""No overselling when buyers race for the last tickets (select_for_update on PostgreSQL)."""

from __future__ import annotations

import threading

import pytest
from django.db import connection, connections

from tickets.models import OrderLine
from tickets.services import PurchaseError

from .factories import make_ticket_type, order_for, paid_event


@pytest.mark.django_db(transaction=True)
def test_concurrent_buyers_cannot_oversell(organiser):
    if connection.vendor != "postgresql":
        pytest.skip("Row locks need PostgreSQL")
    event = paid_event(organiser)
    tt = make_ticket_type(event, quantity_total=5)
    barrier = threading.Barrier(10)
    results: list[str] = []

    def buy() -> None:
        try:
            barrier.wait()
            order_for(event, tt, 1, online=True)
            results.append("ok")
        except PurchaseError:
            results.append("sold out")
        finally:
            connections.close_all()

    threads = [threading.Thread(target=buy) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("ok") == 5 and results.count("sold out") == 5
    assert OrderLine.objects.filter(ticket_type=tt).count() == 5
