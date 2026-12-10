"""Admin area (/manage/): the sidebar and overview show each role only its own parts."""

from __future__ import annotations

import pytest
from django.urls import reverse
from django.utils.html import escape

from core.manage_stats import greeting_name

pytestmark = pytest.mark.django_db
MANAGE = "/manage/"


def page(client, user) -> str:
    client.force_login(user)
    response = client.get(MANAGE)
    assert response.status_code == 200
    return response.content.decode()


def test_student_cannot_open_manage(client, student):
    client.force_login(student)
    assert client.get(MANAGE).status_code in (302, 403)


def test_organiser_sees_events_but_not_money_or_approvals(client, organiser):
    html = page(client, organiser)
    assert reverse("events_manage:list") in html
    assert "Your events" in html
    assert reverse("payments_manage:donations") not in html
    assert reverse("ticketing:index") not in html
    assert reverse("events_manage:approvals") not in html
    assert "Received for tickets" not in html
    assert "Recent activity" not in html


def test_treasurer_sees_the_dinner_only(client, treasurer, career_week):
    html = page(client, treasurer)
    dinner = career_week.dinner_event
    assert "Here's how the Dinner is going." in html
    assert escape(dinner.title) in html
    # Ticket figures come from the ticketing partner (none reported yet).
    assert "Received for tickets" in html and "Tickets are sold by the ticketing partner" in html
    assert reverse("ticketing:sales", args=[dinner.slug]) in html
    assert reverse("events_manage:attendees", args=[dinner.slug]) in html
    assert "The site" not in html and "Coming up" not in html
    assert reverse("events_manage:approvals") not in html
    assert reverse("admin:index") not in html


def test_super_admin_sees_the_site_not_the_dinner(client, super_admin, career_week):
    html = page(client, super_admin)
    assert "The whole site at a glance." in html
    assert "Received for tickets" not in html
    assert reverse("payments_manage:donations") not in html
    assert reverse("ticketing:index") in html  # connects the partner's module
    # ...but every content page is in the menu (user decision: edits all content).
    assert reverse("events_manage:list") in html and reverse("events_manage:approvals") in html
    assert reverse("programme_manage:awards", args=[career_week.slug]) in html


def test_approver_sees_queue_not_money(client, approver):
    html = page(client, approver)
    assert "Waiting for your approval" in html
    assert reverse("events_manage:approvals") in html
    assert reverse("payments_manage:donations") not in html
    assert reverse("events_manage:create") not in html


def test_super_admin_sees_people_and_activity(client, super_admin):
    html = page(client, super_admin)
    assert "Recent activity" in html
    # No "Site" group in the menu (user decision); the Django admin is still at /admin/.
    assert f'href="{reverse("admin:index")}"' not in html
    assert reverse("admin:core_sitesettings_changelist") not in html


def test_every_manage_page_uses_admin_layout(client, organiser):
    client.force_login(organiser)
    html = client.get(reverse("events_manage:list")).content.decode()
    assert 'class="manage-shell"' in html
    assert 'aria-current="page"' in html


def test_greeting_skips_titles():
    assert greeting_name("Dr Amina Approver") == "Amina"
    assert greeting_name("Prof. Okello") == "Okello"
    assert greeting_name("") == "there"


def test_admin_is_separate_from_public_site(client, organiser):
    html = page(client, organiser)
    assert 'class="admin-bar' in html
    assert "site-header" not in html  # no public header or nav
    assert reverse("sponsors:partners") not in html
    assert "back-to-top" not in html


def test_treasurer_dinner_figures_from_partner_sales(client, treasurer, career_week):
    from ticketing.tests.factories import sale

    dinner = career_week.dinner_event
    sale(dinner, quantity=2, price_ugx=60_000, ticket_type="Couple")
    sale(dinner, price_ugx=120_000, paid_ugx=20_000, status="partial", ticket_type="Single")
    html = page(client, treasurer)
    assert "UGX 140,000" in html  # received: 120,000 + 20,000
    assert "UGX 100,000" in html  # still owed on the Single
    assert "Seats by ticket" in html and "Couple" in html


def test_super_admin_sets_a_new_password_for_someone_locked_out(client, super_admin, treasurer):
    from django.urls import reverse

    from core.models import AuditLog

    url = reverse("core:set_password", args=[treasurer.pk])
    client.force_login(treasurer)
    assert client.get(url).status_code == 403  # only the Super-admin
    client.force_login(super_admin)
    assert url in client.get(reverse("core:person", args=[treasurer.pk])).content.decode()
    new = "maple-candle-river-77"
    r = client.post(url, {"new_password1": new, "new_password2": new})
    assert r.status_code == 302
    treasurer.refresh_from_db()
    assert treasurer.check_password(new)
    log = AuditLog.objects.get(action="user.password_set")
    assert new not in str(log.changes)  # never logged


def test_super_admin_setting_own_password_stays_signed_in(client, super_admin):
    from django.urls import reverse

    client.force_login(super_admin)
    new = "maple-candle-river-77"
    client.post(
        reverse("core:set_password", args=[super_admin.pk]),
        {"new_password1": new, "new_password2": new},
    )
    assert client.get("/manage/").status_code == 200
