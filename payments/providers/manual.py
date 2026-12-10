"""ManualProvider: the donation stays pending and shows payment instructions. The Treasurer
marks it paid by recording an OfflinePayment. Works on day one with no gateway account."""

from __future__ import annotations

from django.http import HttpRequest

from core.models import SiteSettings

from .base import Payable, ProviderError, StartResult, VerifyResult, WebhookResult


class ManualProvider:
    name = "manual"
    is_online = False

    def start(self, payable: Payable, return_url: str) -> StartResult:
        return StartResult(instructions=SiteSettings.load().manual_payment_instructions)

    def verify(self, provider_ref: str) -> VerifyResult:
        raise ProviderError("Manual payments are confirmed by the Treasurer, not verified online.")

    def handle_webhook(self, request: HttpRequest) -> WebhookResult:
        return WebhookResult(valid_signature=False)
