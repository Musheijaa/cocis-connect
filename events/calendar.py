"""Calendar helpers: month grid (FR-02), .ics and Google Calendar links (FR-05), countdown."""

from __future__ import annotations

import calendar
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.utils import timezone

from .models import Event


@dataclass
class Day:
    date: date
    in_month: bool
    is_today: bool
    events: list[Event] = field(default_factory=list)


def month_grid(
    year: int, month: int, events: list[Event], today: date | None = None
) -> list[list[Day]]:
    """Weeks (Mon–Sun) covering the month; each multi-day event appears on every day it spans."""
    today = today or timezone.localdate()
    by_day: dict[date, list[Event]] = defaultdict(list)
    for event in events:
        start = timezone.localtime(event.starts_at).date()
        # An event ending exactly at midnight doesn't occupy the next day.
        end = timezone.localtime(event.ends_at - timedelta(microseconds=1)).date()
        day = start
        while day <= end:
            by_day[day].append(event)
            day += timedelta(days=1)
    weeks = calendar.Calendar(firstweekday=0).monthdatescalendar(year, month)
    return [
        [Day(d, d.month == month, d == today, by_day.get(d, [])) for d in week] for week in weeks
    ]


def month_bounds(year: int, month: int) -> tuple[datetime, datetime]:
    """Aware datetimes (EAT) for the first instant of the month and of the next month."""
    tz = timezone.get_current_timezone()
    start = datetime(year, month, 1, tzinfo=tz)
    nxt = datetime(year + (month == 12), month % 12 + 1, 1, tzinfo=tz)
    return start, nxt


def shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    index = year * 12 + (month - 1) + delta
    return index // 12, index % 12 + 1


# --- .ics ------------------------------------------------------------------------------------


def _ics_escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _fold(line: str) -> str:
    """Fold lines longer than 75 octets (RFC 5545 §3.1)."""
    encoded = line.encode("utf-8")
    if len(encoded) <= 75:
        return line
    parts, current = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(current) + len(b) > (75 if not parts else 74):
            parts.append(current.decode("utf-8"))
            current = b""
        current += b
    parts.append(current.decode("utf-8"))
    return "\r\n ".join(parts)


def _utc(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def event_ics(event: Event) -> str:
    host = settings.SITE_URL.split("://", 1)[-1].split("/")[0].split(":")[0] or "localhost"
    url = settings.SITE_URL + event.get_absolute_url()
    description = event.summary + ("\n\n" + url)
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//CoCIS Events Hub//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:event-{event.pk}@{host}",
        f"DTSTAMP:{_utc(timezone.now())}",
        f"DTSTART:{_utc(event.starts_at)}",
        f"DTEND:{_utc(event.ends_at)}",
        f"SUMMARY:{_ics_escape(event.title)}",
        f"DESCRIPTION:{_ics_escape(description)}",
        f"LOCATION:{_ics_escape(event.venue)}",
        f"URL:{url}",
        f"STATUS:{'CANCELLED' if event.status == Event.Status.CANCELLED else 'CONFIRMED'}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"


def google_calendar_url(event: Event) -> str:
    params = {
        "action": "TEMPLATE",
        "text": event.title,
        "dates": f"{_utc(event.starts_at)}/{_utc(event.ends_at)}",
        "details": f"{event.summary}\n\n{settings.SITE_URL}{event.get_absolute_url()}",
        "location": event.venue,
        "ctz": settings.TIME_ZONE,
    }
    return "https://calendar.google.com/calendar/render?" + urlencode(params)


# --- Countdown -------------------------------------------------------------------------------


def countdown_text(starts_at: datetime, now: datetime | None = None) -> str:
    """'Starts in 3 days, 4 hours' – rendered server-side; JS only refreshes it."""
    seconds = int((starts_at - (now or timezone.now())).total_seconds())
    if seconds <= 0:
        return ""
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60

    def unit(n: int, word: str) -> str:
        return f"{n} {word}{'' if n == 1 else 's'}"

    if days:
        parts = [unit(days, "day")] + ([unit(hours, "hour")] if hours else [])
    elif hours:
        parts = [unit(hours, "hour")] + ([unit(minutes, "minute")] if minutes else [])
    else:
        parts = [unit(max(minutes, 1), "minute")]
    return "Starts in " + ", ".join(parts)


def countdown_parts(starts_at: datetime, now: datetime) -> tuple[int, int, int] | None:
    """(days, hours, minutes) until the start, for countdown tiles; None once started."""
    seconds = int((starts_at - now).total_seconds())
    if seconds <= 0:
        return None
    return seconds // 86400, seconds % 86400 // 3600, seconds % 3600 // 60
