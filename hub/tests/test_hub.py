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


# --- The Super-admin uploads everything ------------------------------------------------------


def pdf(body: bytes = b"") -> object:
    from django.core.files.uploadedfile import SimpleUploadedFile

    return SimpleUploadedFile(
        "guide.pdf", b"%PDF-1.4\n" + body + b"\n%%EOF", content_type="application/pdf"
    )


@pytest.fixture
def media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)


def test_super_admin_posts_with_picture_and_pdf(client, super_admin, media):
    from events.tests.test_images import jpeg

    client.force_login(super_admin)
    assert reverse("hub_manage:list") in client.get("/manage/").content.decode()
    data = form_data(
        image=jpeg(800, 500),
        image_alt="Students at a hackathon",
        attachment=pdf(),
        attachment_name="Application guide",
    )
    assert client.post(reverse("hub_manage:create"), data).status_code == 302
    post = Post.objects.get()
    assert post.posted_by == super_admin and post.image and post.attachment
    assert post.renditions  # WebP copies made for the cards
    html = client.get(post.get_absolute_url()).content.decode()
    assert "Application guide" in html and post.attachment.url in html
    assert "PDF" in client.get(reverse("hub:index")).content.decode()


def test_super_admin_changes_and_removes_files_on_any_post(client, super_admin, organiser, media):
    from events.tests.test_images import jpeg

    post = make_post(organiser)
    client.force_login(super_admin)
    edit = reverse("hub_manage:edit", args=[post.pk])
    data = form_data(image=jpeg(400, 300), image_alt="Poster", attachment=pdf())
    assert client.post(edit, data).status_code == 302
    post.refresh_from_db()
    assert post.image and post.attachment
    cleared = form_data(**{"image-clear": "on", "attachment-clear": "on", "image_alt": ""})
    assert client.post(edit, cleared).status_code == 302
    post.refresh_from_db()
    assert not post.image and not post.attachment


@pytest.mark.parametrize(
    ("content", "message"),
    [(b"not a pdf", "Upload a PDF"), (b"%PDF-1.4 /JavaScript (x)", "scripts")],
)
def test_unsafe_or_fake_pdfs_are_refused(client, super_admin, media, content, message):
    from django.core.files.uploadedfile import SimpleUploadedFile

    client.force_login(super_admin)
    bad = SimpleUploadedFile("x.pdf", content, content_type="application/pdf")
    response = client.post(reverse("hub_manage:create"), form_data(attachment=bad))
    assert response.status_code == 200 and message in response.content.decode()
    assert not Post.objects.exists()


def test_hub_pictures_on_the_site_images_page(client, super_admin, organiser, media):
    from events.tests.test_images import jpeg

    post = make_post(organiser)
    client.force_login(super_admin)
    assert "Student Hub pictures" in client.get(reverse("core:images")).content.decode()
    picked = client.get(reverse("core:image_add", args=["hub"]), {"pick": post.pk})
    assert picked.url == reverse("core:image_edit", args=["hub", post.pk])
    r = client.post(picked.url, {"image": jpeg(400, 300), "image_alt": "Hackathon poster"})
    assert r.status_code == 302
    post.refresh_from_db()
    assert post.image and post.image_alt == "Hackathon poster"


def test_super_admin_overview_shows_the_hub(client, super_admin, organiser):
    make_post(organiser)
    client.force_login(super_admin)
    html = client.get("/manage/").content.decode()
    assert "Student Hub" in html and reverse("hub_manage:list") in html


def test_banner_photo_from_site_images(client, super_admin, media):
    from events.tests.test_images import jpeg

    assert "hub-hero--photo" not in client.get(reverse("hub:index")).content.decode()
    client.force_login(super_admin)
    picked = client.get(reverse("core:image_add", args=["hub_banner"]))
    assert picked.url == reverse("core:image_edit", args=["hub_banner", SiteSettings.load().pk])
    no_alt = client.post(picked.url, {"hub_hero_image": jpeg(1600, 900)})
    assert no_alt.status_code == 200
    r = client.post(
        picked.url, {"hub_hero_image": jpeg(1600, 900), "hub_hero_image_alt": "Students in a lab"}
    )
    assert r.status_code == 302
    html = client.get(reverse("hub:index")).content.decode()
    assert "hub-hero--photo" in html and SiteSettings.load().hub_hero_renditions


# --- Full management: list filters, quick actions, bulk, duplicate ---------------------------


def test_manage_list_counts_filters_and_search(client, super_admin, organiser):
    make_post(organiser, title="Live one", deadline=TODAY + timedelta(days=5))
    make_post(organiser, title="Draft one", status=Post.Status.DRAFT)
    make_post(organiser, title="Closed one", deadline=TODAY - timedelta(days=3))
    make_post(organiser, title="Star one", pinned=True, kind=Post.Kind.SCHOLARSHIP)
    client.force_login(super_admin)
    url = reverse("hub_manage:list")
    html = client.get(url).content.decode()
    assert all(t in html for t in ("Live one", "Draft one", "Closed one", "Star one"))
    assert client.get(url, {"state": "draft"}).context["page"].paginator.count == 1
    assert client.get(url, {"state": "closed"}).context["page"].paginator.count == 1
    assert client.get(url, {"state": "live"}).context["page"].paginator.count == 2
    assert client.get(url, {"state": "featured"}).context["page"].paginator.count == 1
    assert client.get(url, {"kind": "scholarship"}).context["page"].paginator.count == 1
    assert client.get(url, {"q": "draft"}).context["page"].paginator.count == 1
    for sort in ("new", "updated", "deadline", "title"):
        assert client.get(url, {"sort": sort}).status_code == 200


def test_publish_unpublish_and_feature_toggles(client, organiser):
    post = make_post(organiser)
    client.force_login(organiser)
    back = reverse("hub_manage:list") + "?state=live"
    r = client.post(reverse("hub_manage:toggle_publish", args=[post.pk]), {"next": back})
    assert r.url == back
    post.refresh_from_db()
    assert post.status == Post.Status.DRAFT
    client.post(reverse("hub_manage:toggle_publish", args=[post.pk]))
    client.post(reverse("hub_manage:toggle_feature", args=[post.pk]))
    post.refresh_from_db()
    assert post.status == Post.Status.PUBLISHED and post.pinned
    assert AuditLog.objects.filter(action="hub.post_changed").count() == 3
    assert client.get(reverse("hub_manage:toggle_publish", args=[post.pk])).status_code == 405


def test_duplicate_makes_a_draft_copy(client, organiser):
    post = make_post(organiser, deadline=TODAY + timedelta(days=3), pinned=True)
    client.force_login(organiser)
    r = client.post(reverse("hub_manage:duplicate", args=[post.pk]))
    copy = Post.objects.exclude(pk=post.pk).get()
    assert r.url == reverse("hub_manage:edit", args=[copy.pk])
    assert copy.title == "Copy of Software internship" and copy.status == Post.Status.DRAFT
    assert copy.deadline is None and not copy.pinned and copy.slug != post.slug


def test_bulk_actions_touch_only_your_own_posts(client, organiser, other_organiser):
    mine = [make_post(organiser, title=f"Mine {i}") for i in range(2)]
    theirs = make_post(other_organiser, title="Theirs")
    client.force_login(organiser)
    ids = [p.pk for p in mine] + [theirs.pk]
    client.post(reverse("hub_manage:bulk"), {"action": "draft", "ids": ids})
    assert set(Post.objects.filter(status="draft").values_list("pk", flat=True)) == {
        p.pk for p in mine
    }
    confirm = client.post(reverse("hub_manage:bulk"), {"action": "delete", "ids": ids})
    assert confirm.status_code == 200 and "Remove 2 posts" in confirm.content.decode()
    assert Post.objects.count() == 3  # nothing removed before confirming
    client.post(reverse("hub_manage:bulk"), {"action": "delete", "ids": ids, "confirm": "yes"})
    assert list(Post.objects.all()) == [theirs]
    assert AuditLog.objects.filter(action="hub.post_deleted").count() == 2


def test_bulk_needs_an_action_and_posts(client, organiser):
    client.force_login(organiser)
    r = client.post(reverse("hub_manage:bulk"), {"action": "publish"}, follow=True)
    assert "Tick at least one post" in r.content.decode()


def test_quick_actions_on_someone_elses_post_are_refused(client, organiser, other_organiser):
    post = make_post(organiser)
    client.force_login(other_organiser)
    for name in ("toggle_publish", "toggle_feature", "duplicate"):
        assert client.post(reverse(f"hub_manage:{name}", args=[post.pk])).status_code == 403


def test_save_and_add_another(client, organiser):
    client.force_login(organiser)
    r = client.post(reverse("hub_manage:create"), form_data(then="another"))
    assert r.url == reverse("hub_manage:create") and Post.objects.count() == 1
