"""Who posts to the Student Hub: committee members (Organisers) and the Super-admin. Each
poster edits their own posts; the Super-admin edits every post."""

from __future__ import annotations

from typing import Any

from django.shortcuts import get_object_or_404

from accounts.roles import Role, has_role, is_super_admin

from .models import Post


def _active(user: Any) -> bool:
    return bool(getattr(user, "is_authenticated", False) and user.is_active)


def can_post(user: Any, **_: Any) -> bool:
    return _active(user) and (has_role(user, Role.ORGANISER) or is_super_admin(user))


def can_edit_post(user: Any, post: Post) -> bool:
    return can_post(user) and (post.posted_by_id == user.pk or is_super_admin(user))


def post_check(user: Any, pk: int, **_: Any) -> bool:
    return can_edit_post(user, get_object_or_404(Post, pk=pk))
