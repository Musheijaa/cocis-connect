"""After signing in, committee members land on their dashboard; students on the home page."""

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db
PASSWORD = "a-strong-test-password"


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
