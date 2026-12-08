"""Seed: 3 fictional sponsors (clearly marked samples) and Fair exhibitors."""

from __future__ import annotations

from events.models import EventSeries

from .models import Exhibitor, Sponsor, Sponsorship, SponsorTier

P = SponsorTier.Placement

# Spec §2. Names and amounts are editable data (spec §12).
TIERS = [
    (
        "Gold (Lead Sponsor)",
        1,
        12_000_000,
        1,
        False,
        P.PRESENTED_BY,
        True,
        "“Presented by” on all Career Week pages\nHomepage banner\nFeatured profile",
    ),
    (
        "Platinum",
        2,
        6_000_000,
        3,
        False,
        P.SERIES_WIDE,
        True,
        "Large logo on Career Week, Fair and Dinner pages\nProfile with jobs link",
    ),
    (
        "Silver",
        3,
        2_000_000,
        6,
        True,
        P.ALLOCATED,
        False,
        "Logo on the event supported\nLogo on the Partners page",
    ),
    (
        "Exhibitor",
        4,
        0,
        None,
        False,
        P.DIRECTORY,
        False,
        "Listing in the Career Fair exhibitor directory",
    ),
]


def seed_tiers(stdout=None) -> list[SponsorTier]:
    tiers = []
    for name, rank, minimum, slots, in_kind, placement, profile, benefits in TIERS:
        tier, _ = SponsorTier.objects.update_or_create(
            rank=rank,
            defaults={
                "name": name,
                "min_amount_ugx": minimum,
                "max_slots": slots,
                "allows_in_kind": in_kind,
                "placement": placement,
                "has_profile": profile,
                "benefits": benefits,
            },
        )
        tiers.append(tier)
    if stdout:
        stdout.write(f"  {len(tiers)} sponsor tiers")
    return tiers


SPONSORS = [
    ("Kivu Cloud Ltd (sample)", "Fictional cloud hosting company used as sample data."),
    ("Nile Fintech (sample)", "Fictional mobile-money start-up used as sample data."),
    ("Rwenzori Data Labs (sample)", "Fictional data-science consultancy used as sample data."),
]


def seed_sponsors(stdout=None) -> None:
    series = EventSeries.objects.get(slug="career-week-2027")
    sponsors = []
    for name, about in SPONSORS:
        sponsor, _ = Sponsor.objects.update_or_create(
            name=name,
            defaults={
                "about": about,
                "website": "https://example.com",
                "is_sample": True,
                "contact_email": "partners@example.com",
            },
        )
        sponsors.append(sponsor)

    gold, platinum, silver, _ = seed_tiers(stdout)
    Sponsorship.objects.filter(series=series, sponsor__is_sample=True).delete()
    rows_sp = [
        (sponsors[0], gold, 12_000_000, Sponsorship.Status.PLEDGED, series.dinner_event, []),
        (sponsors[1], platinum, 6_000_000, Sponsorship.Status.PAID, series.fair_event, []),
        (
            sponsors[2],
            silver,
            2_000_000,
            Sponsorship.Status.PAID,
            series.fair_event,
            [series.fair_event],
        ),
    ]
    for sponsor, tier, amount, status, allocated, events in rows_sp:
        sp = Sponsorship(
            sponsor=sponsor,
            series=series,
            tier=tier,
            amount_ugx=amount,
            status=status,
            allocated_to=allocated,
        )
        sp.full_clean()
        sp.save()
        sp.events.set(events)
    sponsors[0].jobs_url = sponsors[1].jobs_url = "https://example.com/jobs"
    sponsors[0].save()
    sponsors[1].save()

    Exhibitor.objects.filter(event=series.fair_event).delete()
    rows = [
        (sponsors[0], "A1", "Cloud engineering intern\nJunior DevOps engineer"),
        (sponsors[1], "A2", "Mobile developer (Android)\nQA intern"),
        (sponsors[2], "B1", "Data analyst intern\nGraduate data scientist"),
        (None, "B2", "IT support intern"),
    ]
    for sponsor, booth, roles in rows:
        Exhibitor.objects.create(
            event=series.fair_event,
            sponsor=sponsor,
            company_name=sponsor.name if sponsor else "Mbarara Code Co. (sample)",
            booth=booth,
            roles_offered=roles,
            website="https://example.com",
        )
    if stdout:
        stdout.write(
            f"  {len(sponsors)} sample sponsors (Gold pledged, Platinum and Silver paid), "
            f"{len(rows)} exhibitors"
        )
