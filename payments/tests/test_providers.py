"""Never trust the browser; verify server-side; webhooks signed and idempotent."""

from __future__ import annotations

import json

import httpx
import pytest
from django.test import RequestFactory, override_settings
from django.urls import reverse

from core.models import AuditLog
from payments.models import Payment
from payments.providers.base import VerifyResult
from payments.providers.fake import FakeProvider
from payments.providers.flutterwave import FlutterwaveProvider
from payments.services import confirm_payment
from tickets.models import Order, Ticket
from tickets.tests.factories import make_ticket_type, order_for, paid_event

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def fake_results():
    FakeProvider.results.clear()
    FakeProvider.verify_calls.clear()
    yield FakeProvider.results


@pytest.fixture
def order(organiser):
    event = paid_event(organiser)
    return order_for(
        event, make_ticket_type(event, price_ugx=50_000), 2, provider="fake", online=True
    )


def ok(order, amount=None, currency="UGX", ref="FLW-1"):
    return VerifyResult(
        reference=order.reference,
        successful=True,
        amount_ugx=order.total_ugx if amount is None else amount,
        currency=currency,
        provider_ref=ref,
        status="successful",
    )


def test_return_url_ignores_the_browser_until_verified(client, order, fake_results):
    url = reverse("payments:return", args=["fake"]) + f"?tx_ref={order.reference}&status=successful"
    response = client.get(url)
    assert response.url == order.get_absolute_url()
    order.refresh_from_db()
    assert (
        order.status == Order.Status.PENDING
    )  # the browser said "successful"; the provider didn't
    fake_results[order.reference] = ok(order)
    client.get(url)
    order.refresh_from_db()
    assert order.status == Order.Status.PAID and order.tickets.count() == 2


def test_amount_or_currency_mismatch_is_not_paid(order):
    assert confirm_payment(ok(order, amount=1_000), provider="fake") == "mismatch"
    assert confirm_payment(ok(order, currency="USD"), provider="fake") == "mismatch"
    order.refresh_from_db()
    assert order.status == Order.Status.PENDING
    assert AuditLog.objects.filter(action="payment.mismatch").count() == 2


def test_verify_is_idempotent_no_double_tickets(order):
    assert confirm_payment(ok(order), provider="fake") == "paid"
    assert confirm_payment(ok(order), provider="fake") == "already_paid"
    assert Ticket.objects.filter(order=order).count() == 2
    assert AuditLog.objects.filter(action="order.paid").count() == 1


def post_webhook(client, body, signature="ok"):
    return client.post(
        reverse("payments:webhook", args=["fake"]),
        json.dumps(body),
        content_type="application/json",
        HTTP_X_FAKE_SIGNATURE=signature,
    )


def test_webhook_signature_and_replay(client, order, fake_results):
    fake_results[order.reference] = ok(order)
    assert (
        post_webhook(client, {"id": 7, "tx_ref": order.reference}, signature="bad").status_code
        == 401
    )
    order.refresh_from_db()
    assert order.status == Order.Status.PENDING
    assert post_webhook(client, {"id": 7, "tx_ref": order.reference}).json()["status"] == "paid"
    assert (
        post_webhook(client, {"id": 7, "tx_ref": order.reference}).json()["status"]
        == "duplicate_event"
    )
    assert (
        post_webhook(client, {"id": 8, "tx_ref": order.reference}).json()["status"]
        == "already_paid"
    )
    assert Ticket.objects.filter(order=order).count() == 2
    assert Payment.objects.filter(order=order).count() == 2


def test_webhook_for_expired_order_is_honoured_and_flagged(order, fake_results):
    from datetime import timedelta

    from django.utils import timezone
    from freezegun import freeze_time

    with freeze_time(timezone.now() + timedelta(hours=1)):
        assert confirm_payment(ok(order), provider="fake") == "paid"
    entry = AuditLog.objects.get(action="order.paid")
    assert entry.changes["after_hold_expired"] is True


# --- Flutterwave adapter (no network: httpx.MockTransport) -----------------------------------

FLW = {
    "FLW_SECRET_KEY": "FLWSECK_TEST-x",
    "FLW_WEBHOOK_HASH": "s3cret",
    "FLW_BASE_URL": "https://flw.test",
}


def flw(handler) -> FlutterwaveProvider:
    return FlutterwaveProvider(client=httpx.Client(transport=httpx.MockTransport(handler)))


@override_settings(**FLW)
def test_flutterwave_start_sends_ugx_and_returns_link(order):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["Authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200, json={"status": "success", "data": {"link": "https://checkout.test/abc"}}
        )

    result = flw(handler).start(order, "https://site.test/payments/return/flutterwave/")
    assert result.redirect_url == "https://checkout.test/abc"
    assert seen["url"] == "https://flw.test/v3/payments" and seen["auth"] == "Bearer FLWSECK_TEST-x"
    assert seen["body"]["currency"] == "UGX" and seen["body"]["amount"] == 100_000
    assert seen["body"]["tx_ref"] == order.reference
    assert "mobilemoneyuganda" in seen["body"]["payment_options"]


@override_settings(**FLW)
def test_flutterwave_verify_and_signed_webhook(rf: RequestFactory, order):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["tx_ref"] == order.reference
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "id": 991,
                    "tx_ref": order.reference,
                    "status": "successful",
                    "amount": 100000,
                    "currency": "UGX",
                },
            },
        )

    provider = flw(handler)
    result = provider.verify(order.reference)
    assert result.successful and result.amount_ugx == 100_000 and result.provider_ref == "991"
    body = json.dumps(
        {
            "event": "charge.completed",
            "data": {"id": 991, "tx_ref": order.reference, "status": "successful", "amount": 1},
        }
    )
    unsigned = rf.post("/", body, content_type="application/json")
    assert provider.handle_webhook(unsigned).valid_signature is False
    signed = rf.post("/", body, content_type="application/json", HTTP_VERIF_HASH="s3cret")
    hook = provider.handle_webhook(signed)
    # The amount comes from verify(), not from the (forgeable) payload.
    assert hook.valid_signature and hook.verify.amount_ugx == 100_000
    assert confirm_payment(hook.verify, provider="flutterwave", event_id=hook.event_id) == "paid"
    assert provider.initiate_payment and provider.query_status  # Pesapal-ready names


@override_settings(**FLW)
def test_flutterwave_failed_verify(order):
    provider = flw(
        lambda r: httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "id": 1,
                    "tx_ref": order.reference,
                    "status": "failed",
                    "amount": 100000,
                    "currency": "UGX",
                },
            },
        )
    )
    assert (
        confirm_payment(provider.verify(order.reference), provider="flutterwave")
        == "not_successful"
    )
