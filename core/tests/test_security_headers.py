"""NFR-05: Content-Security-Policy, Permissions-Policy and a rate-limited admin sign-in."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.django_db


def test_csp_allows_only_own_scripts(client):
    csp = client.get("/")["Content-Security-Policy"]
    assert "script-src 'self'" in csp and "unsafe-eval" not in csp
    assert "frame-ancestors 'none'" in csp and "object-src 'none'" in csp


def test_camera_only_on_check_in(client):
    assert "camera=()" in client.get("/")["Permissions-Policy"]


def test_no_inline_scripts_or_handlers_in_pages(client):
    html = client.get("/").content.decode()
    assert "onclick=" not in html and "hx-on" not in html
    assert '"allowEval": false' in html


def test_django_admin_sign_in_uses_rate_limited_login(client):
    r = client.get("/admin/login/?next=/admin/")
    assert r.status_code == 302 and r["Location"].startswith("/accounts/login/")
