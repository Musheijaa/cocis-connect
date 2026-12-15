"""Tell Bing, Yandex and other IndexNow search engines about every page in the sitemap."""

from __future__ import annotations

import json
import urllib.request
from typing import Any
from urllib.parse import urlsplit

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.seo import sitemap_paths

ENDPOINT = "https://api.indexnow.org/indexnow"


class Command(BaseCommand):
    help = "Submit the sitemap's pages to IndexNow (Bing and others). Needs INDEXNOW_KEY."

    def handle(self, *args: Any, **options: Any) -> None:
        key = settings.INDEXNOW_KEY
        if not key:
            raise CommandError("Set INDEXNOW_KEY first (32 hex characters).")
        urls = [settings.SITE_URL + p for p in sitemap_paths()]
        payload = {
            "host": urlsplit(settings.SITE_URL).hostname,
            "key": key,
            "keyLocation": f"{settings.SITE_URL}/{key}.txt",
            "urlList": urls,
        }
        request = urllib.request.Request(
            ENDPOINT,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
            self.stdout.write(f"IndexNow answered {response.status} for {len(urls)} pages.")
