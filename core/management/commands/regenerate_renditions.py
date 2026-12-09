"""Remake the resized WebP copies of every uploaded photo, e.g. after changing the sizes or
quality in core/images.py. Old copies are deleted. Safe to run again."""

from __future__ import annotations

from django.apps import apps
from django.core.management.base import BaseCommand

from core.models import ImageRenditionsMixin


class Command(BaseCommand):
    help = "Regenerate the WebP renditions of all images (after changing sizes or quality)."

    def handle(self, *args, **options) -> None:
        total = 0
        for model in apps.get_models():
            if not issubclass(model, ImageRenditionsMixin) or not model.IMAGE_FIELDS:
                continue
            for obj in model.objects.all():
                changed = []
                for field, renditions_field in model.IMAGE_FIELDS.items():
                    if not getattr(obj, field):
                        continue
                    old = getattr(obj, renditions_field) or {}
                    new = obj.make_renditions_for(field)
                    storage = getattr(obj, field).storage
                    for name in set(old.values()) - set(new.values()):
                        storage.delete(name)
                    setattr(obj, renditions_field, new)
                    changed.append(renditions_field)
                    total += 1
                if changed:
                    type(obj).objects.filter(pk=obj.pk).update(
                        **{f: getattr(obj, f) for f in changed}
                    )
        self.stdout.write(f"Regenerated renditions for {total} image(s).")
