"""Seed: 3 fictional sponsors (clearly marked samples) and Fair exhibitors."""

from __future__ import annotations

from events.models import EventSeries

from .models import Exhibitor, Sponsor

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
        stdout.write(f"  {len(sponsors)} sample sponsors, {len(rows)} exhibitors")
