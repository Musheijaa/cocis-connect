"""FR-10, FR-11, CW-07, CW-09: tiers, placement, partners page, enquiries, Treasurer area."""

from __future__ import annotations

from datetime import datetime

import pytest
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.urls import reverse
from freezegun import freeze_time

from core.models import AuditLog
from events.tests.factories import make_event
from programme.progress import sponsorship_progress
from programme.tests.conftest import EAT
from sponsors.models import Sponsor, SponsorEnquiry, Sponsorship, SponsorTier
from sponsors.seed import TIERS

pytestmark = pytest.mark.django_db
P = SponsorTier.Placement
BEFORE = datetime(2027, 2, 1, 12, tzinfo=EAT)


@pytest.fixture(autouse=True)
def frozen_clock():
    with freeze_time(BEFORE, tick=True):
        yield


@pytest.fixture
def tiers(db):
    out = {}
    for name, rank, minimum, slots, in_kind, placement, profile, benefits in TIERS:
        out[rank] = SponsorTier.objects.create(
            name=name,
            rank=rank,
            min_amount_ugx=minimum,
            max_slots=slots,
            allows_in_kind=in_kind,
            placement=placement,
            has_profile=profile,
            benefits=benefits,
        )
    return out


def sponsor(name):
    return Sponsor.objects.create(name=name, website="https://example.com")


def sponsorship(series, tier, name, amount=None, status=Sponsorship.Status.PAID, events=(), **kw):
    sp = Sponsorship(
        series=series,
        tier=tier,
        sponsor=sponsor(name),
        status=status,
        amount_ugx=amount if amount is not None else tier.min_amount_ugx,
        **kw,
    )
    sp.full_clean()
    sp.save()
    sp.events.set(events)
    return sp


# --- Rules -----------------------------------------------------------------------------------


def test_tier_minimum_enforced(career_week, tiers):
    with pytest.raises(ValidationError, match="starts at UGX 6,000,000"):
        sponsorship(career_week, tiers[2], "Cheap Co", amount=5_999_999)


def test_in_kind_only_where_tier_allows(career_week, tiers):
    sp = sponsorship(
        career_week, tiers[3], "Printer Co", amount=500_000, in_kind_description="Printing"
    )
    assert sp.pk
    with pytest.raises(ValidationError, match="doesn't accept in-kind"):
        sponsorship(
            career_week, tiers[2], "Venue Co", amount=6_000_000, in_kind_description="Venue"
        )


def test_tier_slots_enforced_but_cancelled_frees_a_slot(career_week, tiers):
    first = sponsorship(career_week, tiers[1], "Gold One")
    with pytest.raises(ValidationError, match="All 1 Gold"):
        sponsorship(career_week, tiers[1], "Gold Two")
    # An enquiry doesn't hold a slot.
    sponsorship(career_week, tiers[1], "Gold Maybe", status=Sponsorship.Status.ENQUIRY)
    first.status = Sponsorship.Status.CANCELLED
    first.save()
    sponsorship(career_week, tiers[1], "Gold Two")
    assert tiers[1].slots_left(career_week) == 0
    assert tiers[2].slots_left(career_week) == 3
    assert tiers[4].slots_left(career_week) is None


def test_progress_counts_paid_and_shows_pledged_separately(career_week, tiers, bars_on):
    sponsorship(career_week, tiers[1], "Gold", status=Sponsorship.Status.PLEDGED)
    sponsorship(career_week, tiers[2], "Plat", amount=6_000_000)
    sponsorship(career_week, tiers[3], "Silver", amount=500_000, in_kind_description="Printing")
    sponsorship(career_week, tiers[3], "Gone", status=Sponsorship.Status.CANCELLED)
    sponsorship(career_week, tiers[3], "Maybe", status=Sponsorship.Status.ENQUIRY)
    p = sponsorship_progress(career_week)
    assert (p.raised, p.pledged, p.target) == (6_500_000, 12_000_000, 41_790_500)
    html = (
        __import__("django.test", fromlist=["Client"])
        .Client()
        .get(reverse("programme:series", args=[career_week.slug]))
        .content.decode()
    )
    assert "UGX 6,500,000" in html and "UGX 12,000,000 pledged" in html


# --- Placement -------------------------------------------------------------------------------


TIER_WORDS = ("Gold", "Platinum", "Silver", "Presented by", "Become a partner", "slots left")


def no_tier_words(html: str) -> bool:
    return not any(w in html for w in TIER_WORDS)


def test_series_wide_partners_on_every_series_page_without_tiers(client, career_week, tiers):
    """The public site shows partners without tiers (PLAN.md, Dec 2026): the lead sponsor's
    logo shows like everyone else's, with no "Presented by"."""
    sponsorship(career_week, tiers[1], "Lead Sample Ltd")
    sponsorship(career_week, tiers[2], "Second Sample Ltd")
    for name in ("series", "fair", "dinner"):
        html = client.get(reverse(f"programme:{name}", args=[career_week.slug])).content.decode()
        assert "Lead Sample Ltd" in html and "Second Sample Ltd" in html, name
        assert no_tier_words(html) and "logo-lg" not in html, name
    home = client.get(reverse("core:home")).content.decode()
    assert "Lead Sample Ltd" in home and no_tier_words(home)
    event_page = client.get(career_week.fair_event.get_absolute_url()).content.decode()
    assert "Lead Sample Ltd" in event_page and no_tier_words(event_page)


def test_silver_only_on_allocated_event(client, career_week, tiers):
    sponsorship(career_week, tiers[3], "Third Sample Ltd", events=[career_week.fair_event])
    fair = client.get(reverse("programme:fair", args=[career_week.slug])).content.decode()
    dinner = client.get(reverse("programme:dinner", args=[career_week.slug])).content.decode()
    overview = client.get(reverse("programme:series", args=[career_week.slug])).content.decode()
    assert "Third Sample Ltd" in fair
    assert "Third Sample Ltd" not in dinner and "Third Sample Ltd" not in overview
    assert (
        "Third Sample Ltd" in client.get(career_week.fair_event.get_absolute_url()).content.decode()
    )
    assert (
        "Third Sample Ltd"
        not in client.get(career_week.dinner_event.get_absolute_url()).content.decode()
    )
    # And on the Partners page.
    assert "Third Sample Ltd" in client.get(reverse("sponsors:partners")).content.decode()


def test_home_lists_partners_alphabetically_same_size(client, career_week, tiers):
    sponsorship(career_week, tiers[3], "Alpha Sample Ltd", events=[career_week.fair_event])
    sponsorship(career_week, tiers[2], "Zulu Sample Ltd")
    home = client.get(reverse("core:home")).content.decode()
    assert home.index("Alpha Sample Ltd") < home.index("Zulu Sample Ltd")
    assert "See all partners" in home and "logo-xl" not in home and "logo-md" not in home


@pytest.mark.parametrize("status", [Sponsorship.Status.ENQUIRY, Sponsorship.Status.CANCELLED])
def test_inactive_sponsorships_are_not_public(client, career_week, tiers, status):
    sponsorship(career_week, tiers[2], "Hidden Sample Ltd", status=status)
    for url in (
        reverse("programme:series", args=[career_week.slug]),
        reverse("sponsors:partners"),
        reverse("core:home"),
    ):
        assert "Hidden Sample Ltd" not in client.get(url).content.decode()


def test_unrelated_event_shows_no_series_sponsors(client, career_week, tiers, organiser):
    sponsorship(career_week, tiers[1], "Lead Sample Ltd")
    other = make_event(organiser, title="Standalone")
    assert "Lead Sample Ltd" not in client.get(other.get_absolute_url()).content.decode()


def test_partners_page_just_lists_partners(client, career_week, tiers):
    sponsorship(career_week, tiers[3], "Zulu Sample Ltd")
    sponsorship(career_week, tiers[1], "Alpha Sample Ltd")
    sponsorship(career_week, tiers[4], "Booth Only Ltd")  # exhibitor: in the directory instead
    html = client.get(reverse("sponsors:partners")).content.decode()
    assert html.index("Alpha Sample Ltd") < html.index("Zulu Sample Ltd")
    assert "Booth Only Ltd" not in html
    assert no_tier_words(html) and "UGX" not in html and 'id="enquire"' not in html


def test_every_partner_has_a_profile(client, career_week, tiers):
    gold = sponsorship(career_week, tiers[1], "Lead Sample Ltd")
    silver = sponsorship(career_week, tiers[3], "Third Sample Ltd")
    exhibitor = sponsorship(career_week, tiers[4], "Booth Only Ltd")
    for sp in (gold, silver):
        r = client.get(sp.sponsor.get_absolute_url())
        assert r.status_code == 200 and no_tier_words(r.content.decode())
    assert client.get(exhibitor.sponsor.get_absolute_url()).status_code == 404


def test_get_involved_has_no_sponsor_section_only_exhibit(client, career_week, tiers):
    html = client.get(reverse("programme:get_involved", args=[career_week.slug])).content.decode()
    assert no_tier_words(html) and "UGX 12,000,000" not in html
    assert 'id="enquire"' in html and "Ask to exhibit" in html and 'id="sponsor"' not in html


# --- Enquiries -------------------------------------------------------------------------------


def enquiry_data(**kw):
    data = {
        "company": "Acme",
        "contact_name": "Ann",
        "email": "ann@acme.test",
        "message": "Interested",
        "consent": "on",
        "series": "career-week-2027",
        "next": "/partners/",
    }
    data.update(kw)
    return data


def test_enquiry_creates_record_and_emails_committee(
    client, career_week, tiers, treasurer, django_capture_on_commit_callbacks
):
    cache.clear()
    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(reverse("sponsors:enquire"), enquiry_data(kind="sponsor"))
    assert response.status_code == 302 and response["Location"] == "/partners/"
    enquiry = SponsorEnquiry.objects.get()
    # The public form is for exhibitors only; a posted "kind" is ignored.
    assert enquiry.series == career_week and enquiry.kind == "exhibit" and not enquiry.handled
    assert enquiry.tier_interest is None
    committee = next(m for m in mail.outbox if m.subject.startswith("New exhibit"))
    assert treasurer.email in committee.to and "events@example.com" in committee.to
    assert any(m.to == ["ann@acme.test"] for m in mail.outbox)


def test_enquiry_needs_consent_and_rejects_honeypot(client, career_week, tiers):
    cache.clear()
    assert client.post(reverse("sponsors:enquire"), enquiry_data(consent="")).status_code == 200
    assert client.post(reverse("sponsors:enquire"), enquiry_data(website="spam")).status_code == 200
    assert not SponsorEnquiry.objects.exists()


def test_enquiry_ignores_offsite_next(client, career_week, tiers):
    cache.clear()
    response = client.post(reverse("sponsors:enquire"), enquiry_data(next="https://evil.example/"))
    assert response["Location"] == reverse("sponsors:partners")


def test_enquiry_rate_limited(client, career_week, tiers):
    cache.clear()
    codes = [client.post(reverse("sponsors:enquire"), enquiry_data()).status_code for _ in range(6)]
    assert codes[:5] == [302] * 5 and codes[5] == 429
    cache.clear()


# --- Treasurer area --------------------------------------------------------------------------


@pytest.mark.parametrize("fixture", ["organiser", "approver", "student"])
def test_only_treasurer_manages_sponsorships(client, request, fixture, career_week, tiers):
    client.force_login(request.getfixturevalue(fixture))
    for name in ("list", "sponsorship_create", "enquiries", "sponsor_create"):
        assert client.get(reverse(f"sponsors_manage:{name}")).status_code == 403


def test_treasurer_records_sponsorship_and_change_is_audited(client, career_week, tiers, treasurer):
    company = sponsor("Kivu Sample")
    client.force_login(treasurer)
    data = {
        "sponsor": company.pk,
        "series": career_week.pk,
        "tier": tiers[2].pk,
        "status": "pledged",
        "amount_ugx": "6000000",
        "allocated_to": career_week.fair_event.pk,
    }
    assert client.post(reverse("sponsors_manage:sponsorship_create"), data).status_code == 302
    sp = Sponsorship.objects.get()
    assert AuditLog.objects.filter(
        action="sponsorship.created", object_id=str(sp.pk), actor=treasurer
    ).exists()

    data["status"] = "paid"
    client.post(reverse("sponsors_manage:sponsorship_edit", args=[sp.pk]), data)
    entry = AuditLog.objects.get(action="sponsorship.changed", object_id=str(sp.pk))
    assert entry.changes == {"status": ["pledged", "paid"]}


def test_treasurer_form_enforces_tier_rules(client, career_week, tiers, treasurer):
    client.force_login(treasurer)
    response = client.post(
        reverse("sponsors_manage:sponsorship_create"),
        {
            "sponsor": sponsor("Cheap").pk,
            "series": career_week.pk,
            "tier": tiers[1].pk,
            "status": "paid",
            "amount_ugx": "100",
        },
    )
    assert response.status_code == 200 and not Sponsorship.objects.exists()


def test_events_must_belong_to_series(client, career_week, tiers, treasurer, organiser):
    other = make_event(organiser, title="Elsewhere")
    client.force_login(treasurer)
    response = client.post(
        reverse("sponsors_manage:sponsorship_create"),
        {
            "sponsor": sponsor("X").pk,
            "series": career_week.pk,
            "tier": tiers[3].pk,
            "status": "paid",
            "amount_ugx": "2000000",
            "events": [other.pk],
        },
    )
    assert response.status_code == 200 and not Sponsorship.objects.exists()


def test_fair_organiser_manages_exhibitors(client, career_week, organiser):
    client.force_login(organiser)
    response = client.post(
        reverse("programme_manage:exhibitors", args=[career_week.slug]),
        {
            "ex-TOTAL_FORMS": "1",
            "ex-INITIAL_FORMS": "0",
            "ex-0-company_name": "Booth Co",
            "ex-0-booth": "C3",
            "ex-0-roles_offered": "Intern",
        },
    )
    assert response.status_code == 302
    assert career_week.fair_event.exhibitors.get().company_name == "Booth Co"
