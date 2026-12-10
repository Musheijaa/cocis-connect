"""Never trust the browser; verify server-side; webhooks signed and idempotent. Donations are
the only thing paid online here (tickets are sold by the ticketing partner)."""

from __future__ import annotations

import json

import httpx
import pytest
from django.test import RequestFactory, override_settings
from django.urls import reverse

from core.models import AuditLog
from payments.models import Donation, Payment
from payments.providers.base import VerifyResult
from payments.providers.fake import FakeProvider
from payments.providers.flutterwave import FlutterwaveProvider
from payments.services import confirm_payment

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def fake_results():
    FakeProvider.results.clear()
    FakeProvider.verify_calls.clear()
    yield FakeProvider.results


@pytest.fixture
def donation(career_week):
    return Donation.objects.create(
        series=career_week,
        name="Old Boy",
        email="alum@example.com",
        phone="0700000000",
        amount_ugx=100_000,
        provider="fake",
    )


def ok(donation, amount=None, currency="UGX", ref="FLW-1"):
    return VerifyResult(
        reference=donation.reference,
        successful=True,
        amount_ugx=donation.amount_ugx if amount is None else amount,
        currency=currency,
        provider_ref=ref,
        status="successful",
    )


def test_return_url_ignores_the_browser_until_verified(client, donation, fake_results):
    url = (
        reverse("payments:return", args=["fake"])
        + f"?tx_ref={donation.reference}&status=successful"
    )
    response = client.get(url)
    assert response.url == donation.get_absolute_url()
    donation.refresh_from_db()
    assert donation.status == Donation.Status.PENDING  # the browser said so; the provider didn't
    fake_results[donation.reference] = ok(donation)
    client.get(url)
    donation.refresh_from_db()
    assert donation.status == Donation.Status.PAID


def test_unknown_reference_on_return_is_404(client):
    url = reverse("payments:return", args=["fake"]) + "?tx_ref=ORD-OLD123"
    assert client.get(url).status_code == 404


def test_amount_or_currency_mismatch_is_not_paid(donation):
    assert confirm_payment(ok(donation, amount=1_000), provider="fake") == "mismatch"
    assert confirm_payment(ok(donation, currency="USD"), provider="fake") == "mismatch"
    donation.refresh_from_db()
    assert donation.status == Donation.Status.PENDING
    assert AuditLog.objects.filter(action="payment.mismatch").count() == 2


def test_verify_is_idempotent_one_receipt(donation):
    assert confirm_payment(ok(donation), provider="fake") == "paid"
    assert confirm_payment(ok(donation), provider="fake") == "already_paid"
    assert AuditLog.objects.filter(action="donation.paid").count() == 1


def post_webhook(client, body, signature="ok"):
    return client.post(
        reverse("payments:webhook", args=["fake"]),
        json.dumps(body),
        content_type="application/json",
        HTTP_X_FAKE_SIGNATURE=signature,
    )


def test_webhook_signature_and_replay(client, donation, fake_results):
    ref = donation.reference
    fake_results[ref] = ok(donation)
    assert post_webhook(client, {"id": 7, "tx_ref": ref}, signature="bad").status_code == 401
    donation.refresh_from_db()
    assert donation.status == Donation.Status.PENDING
    assert post_webhook(client, {"id": 7, "tx_ref": ref}).json()["status"] == "paid"
    assert post_webhook(client, {"id": 7, "tx_ref": ref}).json()["status"] == "duplicate_event"
    assert post_webhook(client, {"id": 8, "tx_ref": ref}).json()["status"] == "already_paid"
    assert Payment.objects.filter(donation=donation).count() == 2
    assert AuditLog.objects.filter(action="donation.paid").count() == 1


# --- Flutterwave adapter (no network: httpx.MockTransport) -----------------------------------

FLW = {
    "FLW_SECRET_KEY": "FLWSECK_TEST-x",
    "FLW_WEBHOOK_HASH": "s3cret",
    "FLW_BASE_URL": "https://flw.test",
}


def flw(handler) -> FlutterwaveProvider:
    return FlutterwaveProvider(client=httpx.Client(transport=httpx.MockTransport(handler)))


@override_settings(**FLW)
def test_flutterwave_start_sends_ugx_and_returns_link(donation):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["Authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200, json={"status": "success", "data": {"link": "https://checkout.test/abc"}}
        )

    result = flw(handler).start(donation, "https://site.test/payments/return/flutterwave/")
    assert result.redirect_url == "https://checkout.test/abc"
    assert seen["url"] == "https://flw.test/v3/payments" and seen["auth"] == "Bearer FLWSECK_TEST-x"
    assert seen["body"]["currency"] == "UGX" and seen["body"]["amount"] == 100_000
    assert seen["body"]["tx_ref"] == donation.reference
    assert "mobilemoneyuganda" in seen["body"]["payment_options"]


def _flw_data(donation, status="successful"):
    return {
        "status": "success",
        "data": {
            "id": 991,
            "tx_ref": donation.reference,
            "status": status,
            "amount": 100000,
            "currency": "UGX",
        },
    }


@override_settings(**FLW)
def test_flutterwave_verify_and_signed_webhook(rf: RequestFactory, donation):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["tx_ref"] == donation.reference
        return httpx.Response(200, json=_flw_data(donation))

    provider = flw(handler)
    result = provider.verify(donation.reference)
    assert result.successful and result.amount_ugx == 100_000 and result.provider_ref == "991"
    body = json.dumps(
        {
            "event": "charge.completed",
            "data": {"id": 991, "tx_ref": donation.reference, "status": "successful", "amount": 1},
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
def test_flutterwave_failed_verify(donation):
    provider = flw(lambda r: httpx.Response(200, json=_flw_data(donation, "failed")))
    assert (
        confirm_payment(provider.verify(donation.reference), provider="flutterwave")
        == "not_successful"
    )
