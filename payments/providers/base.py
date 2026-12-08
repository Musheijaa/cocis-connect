"""The payment provider interface (spec §8).

Rules every caller follows:
- Never trust the browser: a payable becomes paid only after verify() or a signed webhook,
  and only if the verified amount and currency match.
- Results are idempotent: the same confirmation can arrive many times.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from django.http import HttpRequest


class Payable(Protocol):
    reference: str
    email: str
    phone: str

    @property
    def amount_ugx(self) -> int: ...

    @property
    def payer_name(self) -> str: ...

    @property
    def description(self) -> str: ...


@dataclass(frozen=True)
class StartResult:
    redirect_url: str = ""  # send the payer here (gateway checkout)
    instructions: str = ""  # or show these (manual / USSD prompt)
    provider_ref: str = ""


@dataclass(frozen=True)
class VerifyResult:
    reference: str  # our reference (tx_ref)
    successful: bool
    amount_ugx: int
    currency: str
    provider_ref: str = ""
    status: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class WebhookResult:
    valid_signature: bool
    event_id: str = ""  # unique per notification, for idempotency
    verify: VerifyResult | None = None
    raw: dict[str, Any] = field(default_factory=dict)


class ProviderError(Exception):
    pass


class PaymentProvider(Protocol):
    name: str
    is_online: bool

    def start(self, payable: Payable, return_url: str) -> StartResult: ...

    def verify(self, provider_ref: str) -> VerifyResult: ...

    def handle_webhook(self, request: HttpRequest) -> WebhookResult: ...
