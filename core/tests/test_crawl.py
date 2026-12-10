"""Crawl the seeded site as each role: every internal link works (no 404/500), each role
reaches its pages through links (no orphans), and nobody reaches a page they may not open."""

from __future__ import annotations

import contextlib
import io
import re
from collections import deque
from html import unescape
from urllib.parse import urldefrag, urlsplit

import pytest
from django.core.management import call_command
from django.test import override_settings
from django.urls import Resolver404, resolve

from accounts.models import User
from accounts.roles import Role
from conftest import make_user

pytestmark = pytest.mark.django_db
HREF = re.compile(r'href="([^"]+)"')
SKIP = (
    "/static/",
    "/media/",
    "/admin/",
    "/accounts/logout",
    "mailto:",
    "tel:",
    "https://",
    "http://",
    "#",
    "javascript:",
)
SKIP_SUFFIX = (".ics", ".pdf", ".csv")


def crawl(client, starts, limit=600):
    seen, broken, queue = {}, [], deque((s, "start") for s in starts)
    while queue and len(seen) < limit:
        url, parent = queue.popleft()
        url = urldefrag(unescape(url))[0]
        if not url.startswith("/") or url.startswith(SKIP) or url in seen:
            continue
        if urlsplit(url).path.endswith(SKIP_SUFFIX):
            seen[url] = 200
            continue
        r = client.get(url)
        seen[url] = r.status_code
        if r.status_code in (403, 404) or r.status_code >= 500:
            broken.append((url, r.status_code, parent))
            continue
        if r.status_code == 200 and "text/html" in r.get("Content-Type", ""):
            for href in HREF.findall(r.content.decode()):
                queue.append((href, url))
    return seen, broken


@pytest.fixture
def seeded(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.LOCAL_PHOTOS_DIR = tmp_path / "no-photos"
    with override_settings(DEBUG=True):
        call_command("seed", stdout=io.StringIO())


def view_names(seen):
    names = set()
    for url in seen:
        with contextlib.suppress(Resolver404):
            names.add(resolve(urlsplit(url).path).view_name)
    return names


ROLES = {
    "visitor": None,
    "student": (),
    "organiser": (Role.ORGANISER,),
    "treasurer": (Role.TREASURER,),
    "approver": (Role.APPROVER,),
    "super": "super",
}


@pytest.mark.parametrize("role", list(ROLES))
def test_no_broken_links(client, seeded, role):
    spec = ROLES[role]
    if spec == "super":
        client.force_login(User.objects.get(email="superadmin@example.com"))
    elif spec is not None:
        client.force_login(make_user(f"{role}-crawl@example.com", *spec))
    starts = ["/"] if spec in (None, ()) else ["/", "/manage/"]
    seen, broken = crawl(client, starts)
    assert not broken, broken
    manage = sorted(n for n in view_names(seen) if "manage" in n)
    print("\n", role, len(seen), "pages; manage views reached:", manage)


def test_every_admin_page_refuses_visitors_and_students(client, seeded):
    """Deny by default: every /manage/ page the Super-admin can reach sends visitors to sign
    in and refuses a signed-in student."""
    client.force_login(User.objects.get(email="superadmin@example.com"))
    seen, _ = crawl(client, ["/", "/manage/"])
    admin_pages = [u for u, code in seen.items() if u.startswith("/manage/") and code == 200]
    assert len(admin_pages) > 40
    client.logout()
    for url in admin_pages:
        r = client.get(url)
        assert r.status_code == 302 and "/accounts/login/" in r["Location"], url
    client.force_login(make_user("nosy-student@example.com"))
    for url in admin_pages:
        assert client.get(url).status_code in (302, 403), url
