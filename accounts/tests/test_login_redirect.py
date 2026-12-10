"""After signing in, committee members land on their dashboard; students on the home page."""

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db
PASSWORD = "a-strong-test-password"


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    """Sign-in is rate limited per address; each test starts with a clean count."""
    from django.core.cache import cache

    cache.clear()


def sign_in(client, user, next_url=""):
    user.set_password(PASSWORD)
    user.save()
    url = reverse("accounts:login") + (f"?next={next_url}" if next_url else "")
    return client.post(url, {"username": user.email, "password": PASSWORD})


@pytest.mark.parametrize("role", ["super_admin", "treasurer", "organiser", "approver"])
def test_committee_lands_on_the_dashboard(client, request, role):
    response = sign_in(client, request.getfixturevalue(role))
    assert response.status_code == 302 and response.url == reverse("core:manage")
    assert client.get(response.url).status_code == 200


def test_student_lands_on_home(client, student):
    assert sign_in(client, student).url == reverse("core:home")


def test_next_still_wins(client, treasurer):
    assert sign_in(client, treasurer, "/hub/").url == "/hub/"


# --- One sign-in for the public site and the admin address ----------------------------------

ADMIN = "http://admin.testserver"


@pytest.fixture
def two_addresses(settings):
    settings.ADMIN_SITE_URL = ADMIN
    settings.SITE_URL = "http://testserver"
    settings.ALLOWED_HOSTS = ["testserver", "admin.testserver"]


def test_committee_sign_in_on_the_public_site_carries_over_to_admin(
    client, treasurer, two_addresses
):
    response = sign_in(client, treasurer)
    assert response.url.startswith(ADMIN + "/accounts/handoff/?t=")
    landed = client.get(response.url, HTTP_HOST="admin.testserver")
    assert landed.status_code == 302 and landed.url == reverse("core:manage")
    assert client.get("/manage/", HTTP_HOST="admin.testserver").status_code == 200
    # The link works once.
    again = client.get(response.url, HTTP_HOST="admin.testserver")
    assert again.url == reverse("accounts:login")


def test_handoff_refuses_forged_tokens_and_the_public_address(client, two_addresses):
    r = client.get("/accounts/handoff/?t=forged", HTTP_HOST="admin.testserver")
    assert r.url == reverse("accounts:login")
    assert client.get("/accounts/handoff/?t=x").status_code == 404


def test_students_and_public_next_stay_on_the_public_site(
    client, student, treasurer, two_addresses
):
    assert sign_in(client, student).url == reverse("core:home")
    client.logout()
    assert sign_in(client, treasurer, "/hub/").url == "/hub/"


def test_handoff_ignores_outside_next(client, treasurer, two_addresses):
    from urllib.parse import parse_qs, urlencode, urlsplit

    url = sign_in(client, treasurer).url
    token = parse_qs(urlsplit(url).query)["t"][0]
    evil = "/accounts/handoff/?" + urlencode({"t": token, "next": "https://evil.example/"})
    assert client.get(evil, HTTP_HOST="admin.testserver").url == reverse("core:manage")


def test_stale_sign_in_page_reloads_instead_of_forbidden(treasurer):
    from django.test import Client

    client = Client(enforce_csrf_checks=True)
    treasurer.set_password(PASSWORD)
    treasurer.save()
    url = reverse("accounts:login") + "?next=/manage/"
    data = {"username": treasurer.email, "password": PASSWORD, "csrfmiddlewaretoken": "stale"}
    client.get(url)
    response = client.post(url, data)
    assert response.status_code == 302 and response.url == url
    page = client.get(response.url).content.decode()
    assert "had expired" in page


def test_other_stale_forms_explain_themselves():
    from django.test import Client

    response = Client(enforce_csrf_checks=True).post(reverse("accounts:logout"))
    assert response.status_code == 403
    assert "This page had expired" in response.content.decode()


# --- Sign-in that forgives copy-paste, explains failures, and lets people pick a password ----


def test_spaces_around_email_and_password_are_forgiven(client, treasurer):
    treasurer.set_password(PASSWORD)
    treasurer.save()
    response = client.post(
        reverse("accounts:login"),
        {"username": f"  {treasurer.email.upper()} ", "password": f" {PASSWORD}  "},
    )
    assert response.status_code == 302 and response.url == reverse("core:manage")


def test_wrong_password_explains_what_to_check(client, treasurer):
    response = client.post(
        reverse("accounts:login"), {"username": treasurer.email, "password": "nope"}
    )
    html = response.content.decode()
    assert response.status_code == 200 and "Caps Lock" in html and "Show password" in html


def test_change_your_own_password(client, treasurer):
    from core.models import AuditLog

    treasurer.set_password(PASSWORD)
    treasurer.save()
    client.force_login(treasurer)
    assert reverse("accounts:password_change") in client.get("/manage/").content.decode()
    new = "mango-river-lamp-42"
    response = client.post(
        reverse("accounts:password_change"),
        {"old_password": PASSWORD, "new_password1": new, "new_password2": new},
    )
    assert response.status_code == 302 and response.url == reverse("core:manage")
    treasurer.refresh_from_db()
    assert treasurer.check_password(new)
    assert client.get("/manage/").status_code == 200  # still signed in
    assert AuditLog.objects.filter(action="user.password_changed").exists()


def test_change_password_needs_sign_in(client):
    response = client.get(reverse("accounts:password_change"))
    assert response.status_code == 302 and reverse("accounts:login") in response.url
