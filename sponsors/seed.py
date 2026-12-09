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


# Fictional sample sponsors: (name, about, logo art (tagline, shape, colour, accent)).
SPONSORS = [
    (
        "Kivu Cloud Ltd (sample)",
        "Fictional cloud hosting company used as sample data.",
        ("Kivu Cloud", "cloud hosting", "hexagon", "#0b6e4f", "#7bd389"),
    ),
    (
        "Nile Fintech (sample)",
        "Fictional mobile-money start-up used as sample data.",
        ("Nile Fintech", "mobile money", "waves", "#1d4ed8", "#38bdf8"),
    ),
    (
        "Rwenzori Data Labs (sample)",
        "Fictional data-science consultancy used as sample data.",
        ("Rwenzori Data Labs", "data science", "mountain", "#334155", "#f59e0b"),
    ),
    (
        "Elgon Telecom (sample)",
        "Fictional mobile network used as sample data.",
        ("Elgon Telecom", "connectivity", "circuit", "#7c3aed", "#f472b6"),
    ),
    (
        "Ssese Solar (sample)",
        "Fictional solar-energy company used as sample data.",
        ("Ssese Solar", "clean energy", "sun", "#ea580c", "#facc15"),
    ),
    (
        "Kampala Robotics (sample)",
        "Fictional robotics and automation firm used as sample data.",
        ("Kampala Robotics", "automation", "diamond", "#be123c", "#0f172a"),
    ),
    (
        "Lakeside Analytics (sample)",
        "Fictional analytics agency used as sample data.",
        ("Lakeside Analytics", "insight", "bars", "#0e7490", "#22d3ee"),
    ),
    (
        "Karamoja AgriTech (sample)",
        "Fictional farming-technology start-up used as sample data.",
        ("Karamoja AgriTech", "smart farming", "leaf", "#15803d", "#a3e635"),
    ),
]


def seed_sponsors(stdout=None) -> None:
    from .logo_art import logo_png

    series = EventSeries.objects.get(slug="career-week-2027")
    sponsors = []
    for name, about, art in SPONSORS:
        sponsor, _ = Sponsor.objects.update_or_create(
            name=name,
            defaults={
                "about": about,
                "website": "https://example.com",
                "is_sample": True,
                "contact_email": "partners@example.com",
            },
        )
        if not sponsor.logo:
            sponsor.logo.save(f"{sponsor.slug}.png", logo_png(*art), save=False)
            sponsor.save()
        sponsors.append(sponsor)

    gold, platinum, silver, _ = seed_tiers(stdout)
    Sponsorship.objects.filter(series=series, sponsor__is_sample=True).delete()
    fair, dinner = series.fair_event, series.dinner_event
    S = Sponsorship.Status
    rows_sp = [
        (sponsors[0], gold, 12_000_000, S.PLEDGED, dinner, [], ""),
        (sponsors[1], platinum, 6_000_000, S.PAID, fair, [], ""),
        (sponsors[3], platinum, 6_500_000, S.PLEDGED, dinner, [], ""),
        (sponsors[2], silver, 2_000_000, S.PAID, fair, [fair], ""),
        (sponsors[5], silver, 2_500_000, S.PAID, fair, [fair], ""),
        (sponsors[6], silver, 2_000_000, S.PLEDGED, fair, [fair, dinner], ""),
        (sponsors[4], silver, 0, S.PLEDGED, dinner, [dinner], "Solar lighting for the terrace"),
    ]
    for sponsor, tier, amount, status, allocated, events, in_kind in rows_sp:
        sp = Sponsorship(
            sponsor=sponsor,
            series=series,
            tier=tier,
            amount_ugx=amount,
            status=status,
            allocated_to=allocated,
            in_kind_description=in_kind,
        )
        sp.full_clean()
        sp.save()
        sp.events.set(events)
    for sponsor in sponsors[:2] + [sponsors[3]]:
        sponsor.jobs_url = "https://example.com/jobs"
        sponsor.save()

    Exhibitor.objects.filter(event=series.fair_event).delete()
    rows = [
        (sponsors[0], "A1", "Cloud engineering intern\nJunior DevOps engineer"),
        (sponsors[1], "A2", "Mobile developer (Android)\nQA intern"),
        (sponsors[2], "B1", "Data analyst intern\nGraduate data scientist"),
        (sponsors[5], "B2", "Embedded systems intern\nHardware technician"),
        (sponsors[7], "C1", "Field data collector\nAndroid developer"),
        (None, "C2", "IT support intern"),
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
            f"  {len(sponsors)} sample sponsors with generated logos (1 Gold, 2 Platinum, "
            f"4 Silver), {len(rows)} exhibitors"
        )
