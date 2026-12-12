"""Connect our Dinner to Custospark by itself, from whatever API key is on Railway (user request
2026-12-12: "fix everything automatically").

Run before every sync (cron-loop.sh runs it at start-up and every 15 minutes), it:
1. asks Custospark which organisation the key belongs to (GET /auth/me);
2. finds the Dinner among that organisation's events (title or slug containing "dinner");
3. the first time it connects to an event, makes it match our site: the date and time from our
   Dinner, the processing fee paid by the buyer, and any ticket type in DINNER_TICKET_TYPES the
   event lacks (existing prices are never changed);
4. links the Reserve your seat buttons to the event's Custospark page, but only with a LIVE key
   and a PUBLISHED event: a TEST key takes real money that never reaches the committee.
Each change is written to the activity log.
"""

from __future__ import annotations

from typing import Any

import httpx
from django.conf import settings
from django.utils import timezone

from core.audit import audit

from .models import TicketingLink
from .sync import CustosparkError, _client, _get, is_configured


def _write(client: httpx.Client, method: str, path: str, body: dict[str, Any]) -> dict:
    try:
        r = client.request(method, path, json=body)
    except httpx.HTTPError:
        raise CustosparkError("Could not reach Custospark to update the event.") from None
    if r.status_code >= 400:
        raise CustosparkError(
            f"Custospark refused {method} {path} ({r.status_code}): {r.text[:200]}"
        )
    return r.json() if r.content else {}


def wanted_types() -> list[tuple[str, int]]:
    """DINNER_TICKET_TYPES, e.g. "Single:120000,Couple:200000,Alumni:150000"."""
    out = []
    for part in settings.DINNER_TICKET_TYPES.split(","):
        name, _, price = part.partition(":")
        if name.strip() and price.strip().isdigit():
            out.append((name.strip(), int(price)))
    return out


def pick_dinner(events: list[dict], current_ref: str) -> dict | None:
    dinners = [e for e in events if "dinner" in f"{e.get('title', '')} {e.get('slug', '')}".lower()
               and str(e.get("status", "")).upper() not in ("CANCELLED", "COMPLETED")]  # fmt: skip
    if not dinners:
        return None
    for e in dinners:
        if e.get("slug") == current_ref:
            return e
    published = [e for e in dinners if str(e.get("status", "")).upper() == "PUBLISHED"]
    return (published or dinners)[0]


def align_event(client: httpx.Client, slug: str, our_event: Any) -> list[str]:
    """Make the Custospark event match our Dinner. Returns what was changed."""
    changed: list[str] = []
    theirs = _get(client, f"/events/{slug}").get("data") or {}
    starts = timezone.localtime(our_event.starts_at).isoformat()
    ends = timezone.localtime(our_event.ends_at).isoformat()
    patch: dict[str, Any] = {}
    if theirs.get("starts_at") != starts or theirs.get("ends_at") != ends:
        patch.update({"starts_at": starts, "ends_at": ends, "timezone": "Africa/Kampala"})
        changed.append(f"date {theirs.get('starts_at')} -> {starts}")
    bearer = settings.CUSTOSPARK_FEE_BEARER
    if bearer and str(theirs.get("processing_fee_bearer", "")).upper() != bearer:
        patch["processing_fee_bearer"] = bearer
        changed.append(f"fee {theirs.get('processing_fee_bearer')} -> {bearer}")
    if patch:
        _write(client, "PATCH", f"/events/{slug}", patch)
    have = {str(t.get("name", "")).strip().lower() for t in theirs.get("ticket_types") or []}
    for name, price in wanted_types():
        if name.lower() not in have:
            _write(client, "POST", f"/events/{slug}/ticket-types",
                   {"name": name, "code": name.upper(), "price": price, "status": "ACTIVE",
                    "quantity_total": settings.DINNER_NEW_TYPE_QUANTITY,
                    "min_per_order": 1, "max_per_order": 10})  # fmt: skip
            changed.append(f"added ticket type {name} at UGX {price:,}")
    return changed


def autoconnect(our_event: Any) -> str:
    """Connect (or re-connect) our Dinner to the key's organisation. Returns a one-line report."""
    if not is_configured():
        return "no Custospark key"
    if our_event is None:
        return "no Dinner on our site"
    link = TicketingLink.objects.filter(event=our_event).first()
    with _client() as c:
        me = _get(c, "/auth/me")
        tenant = (me.get("data") or {}).get("tenant") or {}
        live = str((me.get("api_key") or {}).get("mode", "")).upper() == "LIVE"
        events = _get(c, "/events", {"per_page": 100}).get("data") or []
        dinner = pick_dinner(events, link.partner_event_ref if link else "")
        if dinner is None:
            return f"no Dinner event in Custospark organisation {tenant.get('name')}"
        slug = str(dinner["slug"])
        changes: list[str] = []
        aligned = bool(link and link.aligned_ref == slug)
        if not aligned:
            try:  # once per event; a refusal must not block the connection
                changes = align_event(c, slug, our_event) or ["event already matches our Dinner"]
                aligned = True
            except CustosparkError as e:
                changes = [f"could not update the event (will retry): {e}"]
        status = str((_get(c, f"/events/{slug}").get("data") or {}).get("status", "")).upper()

    page = f"{settings.CUSTOSPARK_SITE_URL}/events/{tenant.get('slug')}/{slug}"
    sell = live and status == "PUBLISHED" and not our_event.has_ended()
    names = ", ".join(n for n, _ in wanted_types())
    values: dict[str, str] = {"partner_event_ref": slug, "embed_url": ""}
    if aligned:
        values["aligned_ref"] = slug
    if sell:
        values["link_url"] = page  # only ever switched on here; off only by a person (Connect)
    elif link is not None and link.partner_event_ref != slug:
        values["link_url"] = ""  # a different event: never send buyers to the old one
    if link is None:
        link = TicketingLink(event=our_event, counting_ticket_types=names, **values)
        link.save()
        changes.append("connected")
    else:
        diff = {k: v for k, v in values.items() if getattr(link, k) != v}
        if diff:
            for k, v in diff.items():
                setattr(link, k, v)
            if "partner_event_ref" in diff:
                link.counting_ticket_types = names
            link.save()
            changes.append("buttons on" if diff.get("link_url") else "connection updated")
    if changes:
        audit(None, "ticketing.autoconnected", our_event,
              changes={"organisation": tenant.get("name"), "event": slug, "live_key": live,
                       "event_status": status, "buttons": bool(link.link_url), "changes": changes})  # fmt: skip
    mode = "LIVE" if live else "TEST"
    return (f"{tenant.get('name')} ({mode} key), event {slug} {status}; buttons "
            f"{'on' if link.link_url else 'off'}; {'; '.join(changes) or 'no changes'}")  # fmt: skip
