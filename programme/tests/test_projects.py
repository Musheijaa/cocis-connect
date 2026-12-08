"""CW-08 project submission and acceptance; project pages."""

from __future__ import annotations

from datetime import datetime

import pytest
from django.core import mail
from django.urls import reverse
from freezegun import freeze_time

from programme.models import Project
from programme.tests.conftest import EAT

pytestmark = pytest.mark.django_db
BEFORE = datetime(2027, 2, 1, 12, tzinfo=EAT)


@pytest.fixture(autouse=True)
def frozen_clock():
    """Sessions created by force_login must not be older than the frozen 'now'."""
    with freeze_time(BEFORE, tick=True) as clock:
        yield clock


def submit(client, series, **overrides):
    data = {
        "title": "SokoLink",
        "team_name": "Team Soko",
        "members": "Ann\nBen",
        "programme": "BSc Computer Science",
        "summary": "Farmers to markets.",
        "consent": "on",
    }
    data.update(overrides)
    with freeze_time(BEFORE):
        return client.post(reverse("programme:submit_project", args=[series.slug]), data)


def test_submission_requires_login(client, career_week):
    with freeze_time(BEFORE):
        response = client.get(reverse("programme:submit_project", args=[career_week.slug]))
    assert response.status_code == 302 and "/accounts/login/" in response["Location"]


def test_student_submits_and_project_stays_hidden_until_accepted(
    client, career_week, student, organiser, django_capture_on_commit_callbacks
):
    client.force_login(student)
    assert submit(client, career_week).status_code == 302
    project = Project.objects.get(title="SokoLink")
    assert project.status == Project.Status.SUBMITTED and project.submitted_by == student
    assert project.event == career_week.fair_event

    client.logout()
    with freeze_time(BEFORE):
        fair_html = client.get(reverse("programme:fair", args=[career_week.slug])).content.decode()
        assert client.get(project.get_absolute_url()).status_code == 404
    assert "SokoLink" not in fair_html

    client.force_login(organiser)
    with django_capture_on_commit_callbacks(execute=True):
        client.post(
            reverse(
                "programme_manage:review_project", args=[career_week.slug, project.pk, "accept"]
            )
        )
    project.refresh_from_db()
    assert project.status == Project.Status.ACCEPTED and project.reviewed_by == organiser
    assert mail.outbox and mail.outbox[-1].to == [student.email]

    client.logout()
    with freeze_time(BEFORE):
        fair_html = client.get(reverse("programme:fair", args=[career_week.slug])).content.decode()
        assert client.get(project.get_absolute_url()).status_code == 200
    assert "SokoLink" in fair_html


def test_submission_needs_consent(client, career_week, student):
    client.force_login(student)
    assert submit(client, career_week, consent="").status_code == 200
    assert not Project.objects.exists()


def test_submitter_can_preview_and_edit_until_reviewed(client, career_week, student, organiser):
    client.force_login(student)
    submit(client, career_week)
    project = Project.objects.get()
    with freeze_time(BEFORE):
        html = client.get(project.get_absolute_url()).content.decode()
    assert "Not public yet." in html
    with freeze_time(BEFORE):
        assert client.get(reverse("programme:edit_project", args=[project.slug])).status_code == 200
    project.status = Project.Status.ACCEPTED
    project.save()
    with freeze_time(BEFORE):
        assert client.get(reverse("programme:edit_project", args=[project.slug])).status_code == 404


def test_other_students_cannot_edit(client, career_week, student):
    from conftest import make_user

    client.force_login(student)
    submit(client, career_week)
    project = Project.objects.get()
    client.force_login(make_user("other@test.ug"))
    with freeze_time(BEFORE):
        assert client.get(reverse("programme:edit_project", args=[project.slug])).status_code == 404


def test_only_fair_organisers_review_projects(
    client, career_week, student, other_organiser, approver
):
    client.force_login(student)
    submit(client, career_week)
    project = Project.objects.get()
    url = reverse("programme_manage:review_project", args=[career_week.slug, project.pk, "accept"])
    for user in (student, other_organiser, approver):
        client.force_login(user)
        assert client.post(url).status_code == 403
    project.refresh_from_db()
    assert project.status == Project.Status.SUBMITTED


def test_submission_closed_after_fair(client, career_week, student):
    with freeze_time(datetime(2027, 3, 19, tzinfo=EAT)):
        client.force_login(student)
        assert (
            client.get(reverse("programme:submit_project", args=[career_week.slug])).status_code
            == 404
        )


def test_project_page_open_graph(client, career_week):
    project = Project.objects.create(
        event=career_week.fair_event,
        title="MediTrack",
        team_name="Pulse",
        members="A",
        programme="BSc Computer Science",
        summary="Tracks medicine stock.",
        status=Project.Status.ACCEPTED,
    )
    with freeze_time(BEFORE):
        html = client.get(project.get_absolute_url()).content.decode()
    assert '<meta property="og:title" content="MediTrack">' in html
    assert "Tracks medicine stock." in html and "https://wa.me/?text=" in html


def test_manage_pages_for_organiser(client, career_week, organiser):
    client.force_login(organiser)
    for name in ("projects", "pitch_slots", "awards"):
        assert (
            client.get(reverse(f"programme_manage:{name}", args=[career_week.slug])).status_code
            == 200
        )


def test_pitch_slot_formset_saves(client, career_week, organiser):
    project = Project.objects.create(
        event=career_week.fair_event,
        title="P",
        team_name="T",
        members="A",
        programme="BSc Computer Science",
        summary="S",
        status=Project.Status.ACCEPTED,
    )
    client.force_login(organiser)
    response = client.post(
        reverse("programme_manage:pitch_slots", args=[career_week.slug]),
        {
            "slots-TOTAL_FORMS": "1",
            "slots-INITIAL_FORMS": "0",
            "slots-0-starts_at": "2027-03-18T14:00",
            "slots-0-room": "Hall",
            "slots-0-project": project.pk,
        },
    )
    assert response.status_code == 302
    assert project.pitch_slot.room == "Hall"
