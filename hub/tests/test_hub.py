"""Student Hub: public pages, filters, deadlines and who may post."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.urls import reverse
from freezegun import freeze_time

from core.models import AuditLog, SiteSettings
from hub.models import Post

pytestmark = pytest.mark.django_db
EAT = ZoneInfo("Africa/Kampala")
TODAY = date(2027, 2, 1)


@pytest.fixture(autouse=True)
def frozen():
    with freeze_time(datetime(2027, 2, 1, 10, tzinfo=EAT), tick=True):
        yield


def make_post(user, **fields) -> Post:
    defaults = {
        "kind": Post.Kind.INTERNSHIP,
        "title": "Software internship",
        "organisation": "Example Labs",
        "summary": "Three months building real products.",
        "posted_by": user,
    }
    return Post.objects.create(**{**defaults, **fields})


def test_student_hub_is_in_the_nav_after_events(client):
    html = client.get(reverse("core:home")).content.decode()
    events = html.index(">Events</a>")
    assert events < html.index(">Student Hub</a>", events)
    assert reverse("hub:index") in html


def test_index_lists_open_published_posts_only(client, organiser):
    make_post(organiser, title="Open one", deadline=TODAY + timedelta(days=20))
    make_post(organiser, title="No deadline")
    make_post(organiser, title="Old one", deadline=TODAY - timedelta(days=1))
    make_post(organiser, title="Secret draft", status=Post.Status.DRAFT)
    html = client.get(reverse("hub:index")).content.decode()
    assert "Open one" in html and "No deadline" in html
    assert "Old one" not in html and "Secret draft" not in html
    assert "See 1 closed opportunity" in html
    closed = client.get(reverse("hub:index") + "?show=closed").content.decode()
    assert "Old one" in closed and "Open one" not in closed


def test_filter_by_kind_and_search(client, organiser):
    make_post(organiser, title="Kampala hackathon", kind=Post.Kind.HACKATHON, location="Kampala")
    make_post(organiser, title="Data scholarship", kind=Post.Kind.SCHOLARSHIP)
    html = client.get(reverse("hub:index") + "?kind=hackathon").content.decode()
    assert "Kampala hackathon" in html and "Data scholarship" not in html
    html = client.get(reverse("hub:index") + "?q=scholarship").content.decode()
    assert "Data scholarship" in html and "Kampala hackathon" not in html
    html = client.get(reverse("hub:index") + "?kind=nonsense").content.decode()
    assert "Kampala hackathon" in html and "Data scholarship" in html


def test_featured_and_closing_soon(client, organiser):
    make_post(organiser, title="Big one", pinned=True)
    make_post(organiser, title="Hurry up", deadline=TODAY + timedelta(days=2))
    html = client.get(reverse("hub:index")).content.decode()
    assert "Featured" in html and "Big one" in html
    assert "Closing soon" in html and "Hurry up" in html


@pytest.mark.parametrize(
    ("days", "label"),
    [(None, "Open"), (-1, "Closed"), (0, "Closes today"), (1, "Closes tomorrow"),
     (5, "5 days left"), (30, "Closes 3 Mar")],
)  # fmt: skip
def test_deadline_labels(organiser, days, label):
    post = make_post(organiser, deadline=None if days is None else TODAY + timedelta(days=days))
    assert post.deadline_label == label


def test_detail_page_with_apply_link_and_sharing(client, organiser):
    post = make_post(organiser, link_url="https://apply.example/x", body="Para one.\n\nPara two.")
    html = client.get(post.get_absolute_url()).content.decode()
    assert "https://apply.example/x" in html and "Apply or register" in html
    assert "<p>Para one.</p>" in html and "<p>Para two.</p>" in html
    assert "https://wa.me/?text=" in html and 'property="og:title"' in html


def test_drafts_are_hidden_but_the_poster_can_preview(client, organiser, other_organiser):
    post = make_post(organiser, status=Post.Status.DRAFT)
    assert client.get(post.get_absolute_url()).status_code == 404
    client.force_login(other_organiser)
    assert client.get(post.get_absolute_url()).status_code == 404
    client.force_login(organiser)
    assert "only you can see this" in client.get(post.get_absolute_url()).content.decode()


def test_join_group_link_from_settings(client):
    assert "Join the group" not in client.get(reverse("hub:index")).content.decode()
    s = SiteSettings.load()
    s.hub_group_url = "https://chat.whatsapp.com/example"
    s.save()
    html = client.get(reverse("hub:index")).content.decode()
    assert "Join the group" in html and "https://chat.whatsapp.com/example" in html


def test_search_box_finds_hub_posts(client, organiser):
    make_post(organiser, title="Cloud bootcamp", kind=Post.Kind.TRAINING)
    html = client.get(reverse("core:search") + "?q=bootcamp").content.decode()
    assert "Student Hub" in html and "Cloud bootcamp" in html


# --- Posting ---------------------------------------------------------------------------------


def form_data(**extra):
    return {
        "kind": "hackathon",
        "title": "Weekend hackathon",
        "organisation": "Example Hub",
        "summary": "48 hours, teams of four.",
        "body": "",
        "link_url": "https://example.org/hack",
        "deadline": "2027-02-20",
        "location": "Kampala",
        "who_for": "All years",
        "image_alt": "",
        "publish": "on",
        **extra,
    }


def test_only_organisers_and_super_admin_post(client, student, approver, organiser):
    url = reverse("hub_manage:create")
    for user in (student, approver):
        client.force_login(user)
        assert client.get(url).status_code in (302, 403), user.email
    client.force_login(organiser)
    assert client.get(url).status_code == 200


def test_organiser_posts_and_it_is_live_and_audited(client, organiser):
    client.force_login(organiser)
    assert client.post(reverse("hub_manage:create"), form_data()).status_code == 302
    post = Post.objects.get()
    assert post.posted_by == organiser and post.status == Post.Status.PUBLISHED
    assert post.slug == "weekend-hackathon" and post.published_at is not None
    assert AuditLog.objects.filter(action="hub.post_created", object_id=str(post.pk)).exists()
    client.logout()
    assert "Weekend hackathon" in client.get(reverse("hub:index")).content.decode()


def test_draft_when_publish_is_unticked(client, organiser):
    client.force_login(organiser)
    client.post(reverse("hub_manage:create"), form_data(publish=""))
    assert Post.objects.get().status == Post.Status.DRAFT


def test_organisers_edit_only_their_own_super_admin_edits_all(
    client, organiser, other_organiser, super_admin
):
    post = make_post(organiser)
    edit = reverse("hub_manage:edit", args=[post.pk])
    client.force_login(other_organiser)
    assert client.get(edit).status_code == 403
    assert client.post(reverse("hub_manage:delete", args=[post.pk])).status_code == 403
    assert post.title not in client.get(reverse("hub_manage:list")).content.decode()
    client.force_login(super_admin)
    assert client.post(edit, form_data(title="Renamed")).status_code == 302
    post.refresh_from_db()
    assert post.title == "Renamed" and post.posted_by == organiser
    log = AuditLog.objects.get(action="hub.post_changed")
    assert log.changes["title"] == ["Software internship", "Renamed"]


def test_remove_is_audited(client, organiser):
    post = make_post(organiser)
    client.force_login(organiser)
    client.post(reverse("hub_manage:delete", args=[post.pk]))
    assert not Post.objects.exists()
    assert AuditLog.objects.filter(action="hub.post_deleted").exists()


def test_picture_needs_a_description(client, organiser):
    from events.tests.test_images import jpeg

    client.force_login(organiser)
    image = jpeg(400, 300)
    response = client.post(reverse("hub_manage:create"), {**form_data(), "image": image})
    assert response.status_code == 200 and not Post.objects.exists()
    assert "Describe the picture" in response.content.decode()


def test_manage_menu_has_the_hub_for_organisers(client, organiser):
    client.force_login(organiser)
    assert reverse("hub_manage:list") in client.get("/manage/").content.decode()
