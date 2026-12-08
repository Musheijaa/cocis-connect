"""Milestone 9 hardening checks across the seeded site:
NFR-02 page weight, NFR-03 accessibility basics, NFR-04 consent, NFR-05 security headers."""

from __future__ import annotations

import importlib
import inspect
import io
from html.parser import HTMLParser
from pathlib import Path

import pytest
from django import forms
from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.management import call_command
from django.test import override_settings

from events.models import Event, EventSeries
from programme.models import Project

pytestmark = pytest.mark.django_db
BUDGET_BYTES = 500_000
SKIP_INPUT_TYPES = {"hidden", "submit", "button", "image", "reset"}


class PageAudit(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lang = None
        self.h1 = 0
        self.ids: list[str] = []
        self.label_for: set[str] = set()
        self.controls: list[dict] = []
        self.images: list[dict] = []
        self.styles: list[str] = []
        self.scripts: list[str] = []
        self._label_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        a = {k: (v or "") for k, v in attrs}
        if "id" in a:
            self.ids.append(a["id"])
        if tag == "html":
            self.lang = a.get("lang")
        elif tag == "h1":
            self.h1 += 1
        elif tag == "label":
            self._label_depth += 1
            if a.get("for"):
                self.label_for.add(a["for"])
        elif tag in ("input", "select", "textarea"):
            if tag != "input" or a.get("type", "text") not in SKIP_INPUT_TYPES:
                self.controls.append({**a, "_tag": tag, "_in_label": self._label_depth > 0})
        elif tag == "img":
            self.images.append(a)
        elif tag == "link" and a.get("rel") == "stylesheet":
            self.styles.append(a["href"])
        elif tag == "script" and a.get("src"):
            self.scripts.append(a["src"])

    def handle_endtag(self, tag: str) -> None:
        if tag == "label":
            self._label_depth = max(0, self._label_depth - 1)

    def unlabelled(self) -> list[str]:
        return [
            f"{c['_tag']} name={c.get('name')}"
            for c in self.controls
            if not (
                c["_in_label"]
                or c.get("aria-label")
                or c.get("aria-labelledby")
                or c.get("id") in self.label_for
            )
        ]


@pytest.fixture
def seeded():
    with override_settings(DEBUG=True):
        call_command("seed", stdout=io.StringIO())


def public_pages() -> list[str]:
    cw = EventSeries.objects.get(kind=EventSeries.Kind.CAREER_WEEK)
    fair = cw.fair_event
    pages = [
        "/",
        "/events/",
        "/events/?view=month",
        "/events/?when=past",
        "/partners/",
        "/archive/",
        "/search/?q=career",
        "/decides/",
        "/football/",
        "/privacy/",
        "/accounts/login/",
        "/accounts/signup/",
        cw.get_absolute_url(),
        f"/{cw.slug}/fair/",
        f"/{cw.slug}/fair/exhibitors/",
        f"/{cw.slug}/dinner/",
        f"/{cw.slug}/get-involved/",
        f"/{cw.slug}/donate/",
        f"/events/{fair.slug}/tickets/",
    ]
    pages += [e.get_absolute_url() for e in Event.objects.published()]
    pages += [p.get_absolute_url() for p in Project.objects.accepted()[:2]]
    return pages


def audit(client, url: str) -> tuple[PageAudit, bytes]:
    response = client.get(url, follow=True)
    assert response.status_code == 200, url
    parser = PageAudit()
    parser.feed(response.content.decode())
    return parser, response.content


def test_public_pages_meet_accessibility_basics(client, seeded):
    problems = []
    for url in public_pages():
        page, _ = audit(client, url)
        if page.lang != "en-GB":
            problems.append(f"{url}: html lang")
        if page.h1 != 1:
            problems.append(f"{url}: {page.h1} h1 elements")
        if missing := [i.get("src") for i in page.images if "alt" not in i]:
            problems.append(f"{url}: img without alt {missing}")
        if unlabelled := page.unlabelled():
            problems.append(f"{url}: unlabelled {unlabelled}")
        if dupes := {i for i in page.ids if page.ids.count(i) > 1}:
            problems.append(f"{url}: duplicate ids {dupes}")
    assert not problems, "\n".join(problems)


def _static_size(url: str) -> int:
    path = finders.find(url.removeprefix(settings.STATIC_URL).split("?")[0])
    assert path, url
    return Path(path).stat().st_size


def _eager_image_size(img: dict) -> int:
    if img.get("loading") == "lazy" or not img.get("src", "").startswith(settings.MEDIA_URL):
        return 0
    file = Path(settings.MEDIA_ROOT) / img["src"].removeprefix(settings.MEDIA_URL)
    return file.stat().st_size if file.exists() else 0


def test_home_and_event_pages_under_500_kb(client, seeded):
    """NFR-02: HTML + CSS + JS + images loaded up front (lazy images load on scroll)."""
    cw = EventSeries.objects.get(kind=EventSeries.Kind.CAREER_WEEK)
    for url in ["/", cw.fair_event.get_absolute_url(), "/events/freshers-social-2026/"]:
        page, html = audit(client, url)
        total = (
            len(html)
            + sum(_static_size(u) for u in page.styles + page.scripts)
            + sum(_eager_image_size(i) for i in page.images)
        )
        assert total < BUDGET_BYTES, f"{url}: {total:,} bytes"


def test_security_headers(client):
    response = client.get("/")
    assert response["X-Frame-Options"] == "DENY"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Referrer-Policy"] == "same-origin"


# Forms used only by signed-in staff to record business contacts, or that look up an
# existing account without storing anything, don't need a consent box.
CONSENT_EXEMPT = {"sponsors.SponsorForm", "accounts.OutboxPasswordResetForm"}
PERSONAL_FIELDS = {
    "email",
    "phone",
    "reg_number",
    "full_name",
    "buyer_name",
    "contact_name",
    "members",
}


def test_every_personal_data_form_asks_for_consent():
    from events.rsvp import RSVPForm

    found = {"events.RSVPForm": RSVPForm}
    for app in [
        "accounts",
        "events",
        "programme",
        "sponsors",
        "tickets",
        "payments",
        "football",
        "elections",
        "archive",
        "core",
    ]:
        try:
            module = importlib.import_module(f"{app}.forms")
        except ModuleNotFoundError:
            continue
        for name, cls in inspect.getmembers(module, inspect.isclass):
            if cls.__module__ == module.__name__ and issubclass(cls, forms.BaseForm):
                found[f"{app}.{name}"] = cls
    missing = [
        name
        for name, cls in found.items()
        if PERSONAL_FIELDS & set(cls.base_fields)
        and "consent" not in cls.base_fields
        and name not in CONSENT_EXEMPT
    ]
    assert not missing
    assert "consent" in RSVPForm.base_fields


def test_search_is_rate_limited(client):
    from django.core.cache import cache

    cache.clear()  # earlier tests in this process share the in-memory cache
    for _ in range(60):
        assert client.get("/search/?q=ab").status_code == 200
    assert client.get("/search/?q=ab").status_code == 429
