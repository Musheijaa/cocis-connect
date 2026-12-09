"""Seed: 8 fictional Fair projects, 4 pitch slots, 4 award categories with nominees."""

from __future__ import annotations

from accounts.models import User
from events.models import EventSeries
from events.seed import eat

from .models import AwardCategory, Nominee, PitchSlot, Project

PROJECTS = [
    (
        "SokoLink",
        "Team Soko",
        "BSc Software Engineering",
        "A marketplace that connects smallholder farmers to market vendors over USSD and WhatsApp.",
    ),
    (
        "MediTrack",
        "Pulse Devs",
        "BSc Computer Science",
        "Tracks essential medicine stock across health centres and predicts stock-outs.",
    ),
    (
        "BodaSafe",
        "Ride Right",
        "Bachelor of Information Technology",
        "Verifies boda boda riders and shares live trips with a trusted contact.",
    ),
    (
        "Lugha AI",
        "Tongue Twisters",
        "BSc Computer Science",
        "Speech-to-text for Luganda and Runyankore, trained on community recordings.",
    ),
    (
        "ArchiveIt",
        "Paper Trail",
        "Bachelor of Records and Archives Management",
        "Digitises and indexes paper records for district offices, with full-text search.",
    ),
    (
        "ShelfSense",
        "Bookworms",
        "Bachelor of Library and Information Science",
        "A low-cost library catalogue and lending system for secondary schools.",
    ),
    (
        "SaccoBooks",
        "Ledger Lads",
        "Bachelor of Information Systems and Technology",
        "Simple bookkeeping and loan tracking for village savings groups.",
    ),
    (
        "Campus Pulse",
        "Signal",
        "BSc Software Engineering",
        "Anonymous student feedback on campus services, with dashboards for the Guild.",
    ),
]

CATEGORIES = [
    ("Best Final-Year Project", "The most complete and impactful project at the Fair.", True),
    ("Best Pitch", "The clearest, most convincing pitch to the industry panel.", True),
    ("Innovation Award", "The boldest new idea.", False),
    ("Class Leadership Award", "A finalist who led and served the Class of 2027.", False),
]


def seed_programme(stdout=None) -> None:
    series = EventSeries.objects.get(slug="career-week-2027")
    fair, dinner = series.fair_event, series.dinner_event
    student = User.objects.filter(email="student@example.com").first()

    projects = []
    for title, team, programme, summary in PROJECTS:
        project = Project.objects.filter(event=fair, title=f"{title} (sample)").first() or Project(
            event=fair, title=f"{title} (sample)"
        )
        project.team_name = team
        project.members = "Sample Member One\nSample Member Two\nSample Member Three"
        project.programme = programme
        project.summary = summary + " (Fictional sample project.)"
        project.status = Project.Status.ACCEPTED
        project.submitted_by = student
        project.save()
        projects.append(project)

    PitchSlot.objects.filter(event=fair).delete()
    for i, project in enumerate(projects[:4]):
        PitchSlot.objects.create(
            event=fair, starts_at=eat(2027, 3, 18, 14, 15 * i), room="Main hall", project=project
        )

    AwardCategory.objects.filter(event=dinner).delete()
    for order, (name, description, published) in enumerate(CATEGORIES, start=1):
        category = AwardCategory.objects.create(
            event=dinner,
            name=name,
            description=description,
            order=order,
            nominees_published=published,
        )
        if order <= 2:
            for project in projects[(order - 1) * 3 : (order - 1) * 3 + 3]:
                Nominee.objects.create(
                    category=category,
                    name=project.team_name,
                    project=project,
                    citation=f"For {project.title}.",
                )
        else:
            for person in ("Sample Nominee A", "Sample Nominee B"):
                Nominee.objects.create(category=category, name=person)
    if stdout:
        stdout.write(
            f"  {len(projects)} projects, 4 pitch slots, {len(CATEGORIES)} award categories"
        )
