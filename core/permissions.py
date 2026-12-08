"""Deny-by-default access control for views.

Every non-public view is wrapped in @require(check). A check is a function
(user, **view_kwargs) -> bool. Anonymous users are sent to log in; signed-in users who fail
the check get 403. Object-level checks (e.g. "owns this event") live in each app's
permissions.py and are tested directly.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import Any

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse

from accounts.roles import is_committee

Check = Callable[..., bool]
View = Callable[..., HttpResponse]


def require(check: Check) -> Callable[[View], View]:
    def decorator(view: View) -> View:
        @wraps(view)
        def wrapped(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
            user = request.user
            if not user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not check(user, **kwargs):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        wrapped.access_check = check  # type: ignore[attr-defined]
        return wrapped

    return decorator


def signed_in(user: Any, **_: Any) -> bool:
    return bool(user.is_authenticated and user.is_active)


def committee_member(user: Any, **_: Any) -> bool:
    return is_committee(user)
