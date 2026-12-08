"""FakeProvider for tests and local demos: no network.

Set FakeProvider.results[reference] = VerifyResult(...) to control what verify() returns.
Webhooks are "signed" with the header X-Fake-Signature: ok.
"""

from __future__ import annotations

import json
from typing import ClassVar
from urllib.parse import urlencode

from django.http import HttpRequest

from .base import Payable, StartResult, VerifyResult, WebhookResult


class FakeProvider:
    name = "fake"
    is_online = True
    results: ClassVar[dict[str, VerifyResult]] = {}
    verify_calls: ClassVar[list[str]] = []

    def start(self, payable: Payable, return_url: str) -> StartResult:
        sep = "&" if "?" in return_url else "?"
        return StartResult(redirect_url=return_url + sep + urlencode({"tx_ref": payable.reference}))

    def verify(self, provider_ref: str) -> VerifyResult:
        self.verify_calls.append(provider_ref)
        return self.results.get(
            provider_ref,
            VerifyResult(
                reference=provider_ref,
                successful=False,
                amount_ugx=0,
                currency="UGX",
                status="pending",
            ),
        )

    def handle_webhook(self, request: HttpRequest) -> WebhookResult:
        if request.headers.get("X-Fake-Signature") != "ok":
            return WebhookResult(valid_signature=False)
        payload = json.loads(request.body or b"{}")
        ref = payload.get("tx_ref", "")
        return WebhookResult(
            valid_signature=True,
            event_id=f"fake:{payload.get('id', '')}",
            verify=self.verify(ref),
            raw=payload,
        )
