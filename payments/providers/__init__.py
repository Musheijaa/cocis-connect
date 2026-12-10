"""Provider registry. PAYMENT_PROVIDER in .env picks the provider for new donations."""

from __future__ import annotations

from django.conf import settings

from .base import PaymentProvider, ProviderError
from .fake import FakeProvider
from .flutterwave import FlutterwaveProvider
from .manual import ManualProvider

PROVIDERS: dict[str, type] = {
    "manual": ManualProvider,
    "flutterwave": FlutterwaveProvider,
    "fake": FakeProvider,
}


def get_provider(name: str | None = None) -> PaymentProvider:
    name = name or settings.PAYMENT_PROVIDER
    try:
        return PROVIDERS[name]()
    except KeyError as exc:
        raise ProviderError(f"Unknown payment provider: {name}") from exc


__all__ = ["get_provider", "PaymentProvider", "ProviderError"]
