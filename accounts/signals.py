"""Audit every change to a user's roles (spec §4)."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import Group
from django.db.models.signals import m2m_changed, pre_save
from django.dispatch import receiver

from core.audit import audit
from core.middleware import get_current_user

from .models import User


@receiver(m2m_changed, sender=User.groups.through)
def audit_group_change(
    sender: Any, instance: Any, action: str, reverse: bool, pk_set: set[int] | None, **kwargs: Any
) -> None:
    if action not in {"post_add", "post_remove", "pre_clear"}:
        return
    if reverse:  # group.user_set.add(...)
        users = list(User.objects.filter(pk__in=pk_set or []))
        groups = [instance.name]
    else:
        users = [instance]
        if action == "pre_clear":
            groups = list(instance.groups.values_list("name", flat=True))
        else:
            groups = list(Group.objects.filter(pk__in=pk_set or []).values_list("name", flat=True))
    if not groups:
        return
    verb = {"post_add": "role.granted", "post_remove": "role.revoked", "pre_clear": "role.revoked"}
    for user in users:
        user.__dict__.pop("_role_cache", None)
        audit(get_current_user(), verb[action], user, changes={"roles": sorted(groups)})


@receiver(pre_save, sender=User)
def audit_superuser_flag(sender: Any, instance: User, **kwargs: Any) -> None:
    if not instance.pk:
        return
    old = User.objects.filter(pk=instance.pk).values("is_superuser", "is_staff").first()
    if old is None:
        return
    changed = {
        field: [old[field], getattr(instance, field)]
        for field in ("is_superuser", "is_staff")
        if old[field] != getattr(instance, field)
    }
    if changed:
        audit(get_current_user(), "role.admin_flags_changed", instance, changes=changed)
