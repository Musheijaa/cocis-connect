"""FR-17 approval flow and role permissions."""

from __future__ import annotations

import pytest
from django.core import mail
from django.urls import reverse

from accounts.roles import Role
from conftest import make_user
from core.models import AuditLog
from events import services
from events.models import Event
from events.permissions import (
    can_edit_event,
    can_view_attendees,
    can_view_event,
)
from events.tests.factories import EAT, make_event

pytestmark = pytest.mark.django_db
S = Event.Status


@pytest.fixture
def draft(organiser):
    return make_event(organiser, status=S.DRAFT, title="Robotics Night")


def run_on_commit(django_capture_on_commit_callbacks, fn, *args):
    with django_capture_on_commit_callbacks(execute=True):
        fn(*args)


def test_full_flow_draft_pending_published(
    draft, organiser, approver, django_capture_on_commit_callbacks
):
    run_on_commit(django_capture_on_commit_callbacks, services.submit, draft, organiser)
    draft.refresh_from_db()
    assert draft.status == S.PENDING

    run_on_commit(django_capture_on_commit_callbacks, services.approve, draft, approver)
    draft.refresh_from_db()
    assert draft.status == S.PUBLISHED
    assert draft.approved_by == approver
    assert draft.published_at is not None

    actions = list(
        AuditLog.objects.filter(object_type="events.event")
        .order_by("pk")
        .values_list("action", flat=True)
    )
    assert actions == ["event.pending", "event.published"]
    # Organiser emailed at each change; approvers told about the submission.
    subjects = [m.subject for m in mail.outbox]
    assert "Submitted for approval: Robotics Night" in subjects
    assert "Event waiting for approval: Robotics Night" in subjects
    assert "Published: Robotics Night" in subjects
    published_mail = next(m for m in mail.outbox if m.subject.startswith("Published"))
    assert published_mail.to == [organiser.email]


def test_reject_needs_a_reason_and_emails_it(
    draft, organiser, approver, django_capture_on_commit_callbacks
):
    services.submit(draft, organiser)
    with pytest.raises(services.TransitionError):
        services.reject(draft, approver, "   ")
    run_on_commit(
        django_capture_on_commit_callbacks, services.reject, draft, approver, "Add the venue map."
    )
    draft.refresh_from_db()
    assert draft.status == S.REJECTED
    assert draft.rejection_reason == "Add the venue map."
    assert any("Add the venue map." in m.body for m in mail.outbox)
    # A rejected event can be edited and resubmitted.
    assert can_edit_event(organiser, draft)
    services.submit(draft, organiser)
    draft.refresh_from_db()
    assert draft.status == S.PENDING


def test_only_approvers_and_super_admin_publish(draft, organiser, treasurer, super_admin, approver):
    """Approvers publish; the Super-admin too (user decision 2026-12-09). Nobody else."""
    services.submit(draft, organiser)
    for user in (organiser, treasurer):
        with pytest.raises(services.TransitionError):
            services.approve(draft, user)
    draft.refresh_from_db()
    assert draft.status == S.PENDING
    services.approve(draft, super_admin)
    draft.refresh_from_db()
    assert draft.status == S.PUBLISHED and draft.approved_by == super_admin


def test_super_admin_edits_all_content_but_not_money(client, draft, super_admin, career_week):
    from django.urls import reverse

    from events.permissions import can_create_event, can_edit_event

    assert can_edit_event(super_admin, draft) and can_create_event(super_admin)
    client.force_login(super_admin)
    for url in (
        reverse("events_manage:edit", args=[draft.slug]),
        reverse("events_manage:announcements", args=[draft.slug]),
        reverse("events_manage:approvals"),
        reverse("programme_manage:projects", args=[career_week.slug]),
        reverse("programme_manage:awards", args=[career_week.slug]),
    ):
        assert client.get(url).status_code == 200, url
    assert draft.title in client.get(reverse("events_manage:list")).content.decode()
    for url in (reverse("payments_manage:donations"), reverse("payments_manage:export_payments")):
        assert client.get(url).status_code in (302, 403), url


def test_cannot_publish_a_draft_directly(draft, approver):
    with pytest.raises(services.TransitionError):
        services.approve(draft, approver)


def test_other_organiser_cannot_submit_or_edit(draft, other_organiser):
    assert not can_edit_event(other_organiser, draft)
    with pytest.raises(services.TransitionError):
        services.submit(draft, other_organiser)


def test_co_organiser_can_manage(organiser, other_organiser):
    event = make_event(organiser, status=S.DRAFT, co_organisers=[other_organiser])
    assert can_edit_event(other_organiser, event)


def test_organiser_who_loses_role_loses_access(draft, organiser):
    organiser.groups.clear()
    organiser.refresh_from_db()
    assert not can_edit_event(organiser, draft)


def test_pending_events_are_withdrawn_before_editing(draft, organiser):
    services.submit(draft, organiser)
    assert not can_edit_event(organiser, draft)
    services.withdraw(draft, organiser)
    draft.refresh_from_db()
    assert draft.status == S.DRAFT and can_edit_event(organiser, draft)


def test_published_event_can_be_edited_and_edit_is_audited(client, organiser, other_organiser):
    event = make_event(organiser, title="Robotics Night", venue="Lab 1")
    assert can_edit_event(organiser, event)
    assert not can_edit_event(other_organiser, event)
    client.force_login(organiser)
    response = client.get(reverse("events_manage:edit", args=[event.slug]))
    assert "Changes go live" in response.content.decode()
    form = response.context["form"]
    data = {
        k: v
        for k, v in form.initial.items()
        if v is not None and k not in ("cover_image", "co_organisers")
    }
    data.update(
        {
            "venue": "Main Hall",
            "starts_at": event.starts_at.astimezone(EAT).strftime("%Y-%m-%dT%H:%M"),
            "ends_at": event.ends_at.astimezone(EAT).strftime("%Y-%m-%dT%H:%M"),
            "programme-TOTAL_FORMS": "0",
            "programme-INITIAL_FORMS": "0",
        }
    )
    response = client.post(reverse("events_manage:edit", args=[event.slug]), data)
    assert response.status_code == 302, response.content.decode()[:3000]
    event.refresh_from_db()
    assert event.venue == "Main Hall"
    assert event.status == S.PUBLISHED  # stays live
    entry = AuditLog.objects.get(action="event.edited", object_id=str(event.pk))
    assert entry.changes["status"] == "published"
    assert entry.changes["fields"]["venue"] == ["Lab 1", "Main Hall"]
    assert entry.actor == organiser


def test_published_event_cannot_be_resubmitted(organiser):
    event = make_event(organiser)
    with pytest.raises(services.TransitionError):
        services.submit(event, organiser)


def test_cancelled_event_is_not_editable(organiser):
    event = make_event(organiser, status=S.CANCELLED)
    assert not can_edit_event(organiser, event)


def test_cancel_by_owner_or_approver_only(organiser, other_organiser, approver):
    event = make_event(organiser)
    with pytest.raises(services.TransitionError):
        services.cancel(event, other_organiser)
    services.cancel(event, approver, "Venue unavailable")
    event.refresh_from_db()
    assert event.status == S.CANCELLED
    assert event.cancellation_reason == "Venue unavailable"


def test_attendee_visibility(organiser, other_organiser, treasurer, super_admin, student, approver):
    event = make_event(organiser)
    assert can_view_attendees(organiser, event)
    assert can_view_attendees(treasurer, event)
    assert can_view_attendees(super_admin, event)
    assert not can_view_attendees(other_organiser, event)
    assert not can_view_attendees(approver, event)
    assert not can_view_attendees(student, event)


def test_visibility_of_unpublished_events(draft, organiser, other_organiser, approver, student):
    assert can_view_event(organiser, draft)
    assert not can_view_event(other_organiser, draft)
    assert not can_view_event(approver, draft)  # drafts stay private until submitted
    services.submit(draft, organiser)
    assert can_view_event(approver, draft)
    assert not can_view_event(student, draft)


# --- Views -----------------------------------------------------------------------------------


def test_organiser_creates_event_via_form(client, organiser):
    client.force_login(organiser)
    response = client.post(
        reverse("events_manage:create"),
        {
            "title": "Data Science Meetup",
            "summary": "Talks and pizza.",
            "type": "tech",
            "audience": "all",
            "starts_at": "2027-02-01T17:00",
            "ends_at": "2027-02-01T19:00",
            "venue": "Lab 3",
            "order_in_series": 0,
            "programme-TOTAL_FORMS": "1",
            "programme-INITIAL_FORMS": "0",
            "programme-0-starts_at": "2027-02-01T17:00",
            "programme-0-title": "Welcome",
        },
    )
    assert response.status_code == 302, response.content.decode()[:2000]
    event = Event.objects.get(title="Data Science Meetup")
    assert event.status == S.DRAFT
    assert event.owner == organiser
    assert event.slug == "data-science-meetup"
    assert event.programme_items.get().title == "Welcome"
    # 17:00 entered in EAT is 14:00 UTC.
    assert event.starts_at.utctimetuple()[3] == 14
    assert AuditLog.objects.filter(action="event.created", object_id=str(event.pk)).exists()


def test_event_form_rejects_end_before_start(client, organiser):
    client.force_login(organiser)
    response = client.post(
        reverse("events_manage:create"),
        {
            "title": "Backwards",
            "summary": "x",
            "type": "tech",
            "audience": "all",
            "starts_at": "2027-02-01T17:00",
            "ends_at": "2027-02-01T16:00",
            "venue": "Lab",
            "order_in_series": 0,
            "programme-TOTAL_FORMS": "0",
            "programme-INITIAL_FORMS": "0",
        },
    )
    assert response.status_code == 200
    assert not Event.objects.filter(title="Backwards").exists()


@pytest.mark.parametrize(
    "field", ["budget_ugx", "sponsorship_target_ugx", "contribution_target_ugx"]
)
def test_money_fields_only_for_treasurer(client, organiser, treasurer, field):
    client.force_login(organiser)
    assert field not in client.get(reverse("events_manage:create")).content.decode()
    client.force_login(treasurer)
    assert field in client.get(reverse("events_manage:create")).content.decode()


def test_organiser_cannot_set_budget_by_posting_it(client, organiser):
    client.force_login(organiser)
    client.post(
        reverse("events_manage:create"),
        {
            "title": "Sneaky",
            "summary": "x",
            "type": "tech",
            "audience": "all",
            "starts_at": "2027-02-01T17:00",
            "ends_at": "2027-02-01T19:00",
            "venue": "Lab",
            "order_in_series": 0,
            "programme-TOTAL_FORMS": "0",
            "programme-INITIAL_FORMS": "0",
            "budget_ugx": "999",
            "sponsorship_target_ugx": "999",
            "contribution_target_ugx": "999",
        },
    )
    event = Event.objects.get(title="Sneaky")
    assert event.budget_ugx is None and event.sponsorship_target_ugx is None
    assert event.contribution_target_ugx is None


def test_students_cannot_open_organiser_area(client, student):
    client.force_login(student)
    assert client.get(reverse("events_manage:list")).status_code == 403
    assert client.get(reverse("events_manage:create")).status_code == 403


def test_other_organiser_gets_403_on_edit(client, draft, other_organiser):
    client.force_login(other_organiser)
    assert client.get(reverse("events_manage:edit", args=[draft.slug])).status_code == 403


def test_my_events_lists_only_own_events(client, organiser, other_organiser):
    mine = make_event(organiser, title="Mine")
    make_event(other_organiser, title="Theirs")
    client.force_login(organiser)
    html = client.get(reverse("events_manage:list")).content.decode()
    assert mine.title in html and "Theirs" not in html


def test_approval_views(client, draft, organiser, approver, django_capture_on_commit_callbacks):
    client.force_login(organiser)
    client.post(reverse("events_manage:submit", args=[draft.slug]))
    # Organiser cannot approve their own event.
    assert client.post(reverse("events_manage:approve", args=[draft.slug])).status_code == 403

    client.force_login(approver)
    assert draft.title in client.get(reverse("events_manage:approvals")).content.decode()
    response = client.post(reverse("events_manage:reject", args=[draft.slug]), {"reason": ""})
    assert response.status_code == 200  # reason required
    client.post(reverse("events_manage:reject", args=[draft.slug]), {"reason": "Needs a map"})
    draft.refresh_from_db()
    assert draft.status == S.REJECTED

    client.force_login(organiser)
    client.post(reverse("events_manage:submit", args=[draft.slug]))
    client.force_login(approver)
    client.post(reverse("events_manage:approve", args=[draft.slug]))
    draft.refresh_from_db()
    assert draft.status == S.PUBLISHED and draft.approved_by == approver


def test_transition_endpoints_require_post(client, draft, organiser):
    client.force_login(organiser)
    assert client.get(reverse("events_manage:submit", args=[draft.slug])).status_code == 405


def test_admin_role_holder_can_be_approver_and_organiser(db):
    both = make_user("both@test.ug", Role.ORGANISER, Role.APPROVER)
    event = make_event(both, status=S.DRAFT)
    services.submit(event, both)
    services.approve(event, both)
    event.refresh_from_db()
    assert event.status == S.PUBLISHED
