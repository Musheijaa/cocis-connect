"""Flutterwave adapter (Mobile Money Uganda: MTN, Airtel; and card). Sandbox with test keys.

Docs: https://developer.flutterwave.com/docs (v3: /payments, /transactions/verify_by_reference).
Method names also match a future Pesapal adapter: initiate_payment / query_status.
"""

from __future__ import annotations

import hmac
import json
from typing import Any

import httpx
from django.conf import settings
from django.http import HttpRequest

from .base import Payable, ProviderError, StartResult, VerifyResult, WebhookResult

TIMEOUT = httpx.Timeout(15.0, connect=5.0)


class FlutterwaveProvider:
    name = "flutterwave"
    is_online = True

    def __init__(self, client: httpx.Client | None = None) -> None:
        self.base_url = getattr(settings, "FLW_BASE_URL", "https://api.flutterwave.com").rstrip("/")
        self.secret_key = getattr(settings, "FLW_SECRET_KEY", "")
        self.webhook_hash = getattr(settings, "FLW_WEBHOOK_HASH", "")
        self._client = client

    def _http(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=TIMEOUT)
        return self._client

    def _headers(self) -> dict[str, str]:
        if not self.secret_key:
            raise ProviderError("FLW_SECRET_KEY is not set.")
        return {"Authorization": f"Bearer {self.secret_key}"}

    def start(self, payable: Payable, return_url: str) -> StartResult:
        body = {
            "tx_ref": payable.reference,
            "amount": payable.amount_ugx,
            "currency": "UGX",
            "redirect_url": return_url,
            "payment_options": "mobilemoneyuganda,card",
            "customer": {
                "email": payable.email,
                "phonenumber": payable.phone,
                "name": payable.payer_name,
            },
            "customizations": {"title": "CoCIS Events Hub", "description": payable.description},
        }
        try:
            response = self._http().post(
                f"{self.base_url}/v3/payments", json=body, headers=self._headers()
            )
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderError(f"Could not reach Flutterwave: {exc}") from exc
        link = (data.get("data") or {}).get("link")
        if response.status_code >= 400 or data.get("status") != "success" or not link:
            raise ProviderError(data.get("message") or "Flutterwave refused the payment request.")
        return StartResult(redirect_url=link)

    def verify(self, provider_ref: str) -> VerifyResult:
        """provider_ref is our reference (tx_ref). Server-side check of the real status."""
        try:
            response = self._http().get(
                f"{self.base_url}/v3/transactions/verify_by_reference",
                params={"tx_ref": provider_ref},
                headers=self._headers(),
            )
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderError(f"Could not reach Flutterwave: {exc}") from exc
        tx: dict[str, Any] = data.get("data") or {}
        status = str(tx.get("status", ""))
        amount = tx.get("amount") or 0
        return VerifyResult(
            reference=str(tx.get("tx_ref") or provider_ref),
            successful=data.get("status") == "success" and status == "successful",
            amount_ugx=int(float(amount)) if float(amount) == int(float(amount)) else -1,
            currency=str(tx.get("currency", "")),
            provider_ref=str(tx.get("id", "")),
            status=status or str(data.get("status", "")),
            raw=data,
        )

    def handle_webhook(self, request: HttpRequest) -> WebhookResult:
        """Check the `verif-hash` header, then verify the transaction server-side.
        The payload itself is never trusted for the amount."""
        signature = request.headers.get("verif-hash", "")
        if not self.webhook_hash or not hmac.compare_digest(signature, self.webhook_hash):
            return WebhookResult(valid_signature=False)
        try:
            payload = json.loads(request.body or b"{}")
        except ValueError:
            return WebhookResult(valid_signature=True)
        data = payload.get("data") or {}
        tx_ref = data.get("tx_ref") or data.get("txRef")
        if not tx_ref:
            return WebhookResult(valid_signature=True, raw=payload)
        event_id = f"flw:{data.get('id', '')}:{data.get('status', '')}"
        return WebhookResult(
            valid_signature=True, event_id=event_id, verify=self.verify(tx_ref), raw=payload
        )

    # Pesapal-ready aliases
    initiate_payment = start
    query_status = verify
