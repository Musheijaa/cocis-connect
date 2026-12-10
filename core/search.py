"""FR-18: one box across published events, accepted projects, publicly shown sponsors and
Student Hub posts."""

from __future__ import annotations

from dataclasses import dataclass, field

from django.db.models import Q

MIN_LENGTH = 2
LIMIT = 20


@dataclass
class SearchResults:
    query: str
    events: list = field(default_factory=list)
    projects: list = field(default_factory=list)
    sponsors: list = field(default_factory=list)
    hub: list = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.events) + len(self.projects) + len(self.sponsors) + len(self.hub)


def _terms_q(terms: list[str], fields: list[str]) -> Q:
    """Every term must match at least one field."""
    q = Q()
    for term in terms:
        any_field = Q()
        for f in fields:
            any_field |= Q(**{f"{f}__icontains": term})
        q &= any_field
    return q


def search(query: str) -> SearchResults:
    from events.models import Event
    from programme.models import Project
    from sponsors.models import Sponsor, Sponsorship

    query = " ".join(query.split())[:100]
    results = SearchResults(query=query)
    terms = [t for t in query.split(" ") if t]
    if len(query) < MIN_LENGTH or not terms:
        return results
    results.events = list(
        Event.objects.published()
        .filter(_terms_q(terms, ["title", "summary", "venue", "series__name"]))
        .select_related("series")
        .order_by("-starts_at")[:LIMIT]
    )
    results.projects = list(
        Project.objects.accepted()
        .filter(event__status=Event.Status.PUBLISHED)
        .filter(_terms_q(terms, ["title", "team_name", "summary", "programme"]))
        .order_by("title")[:LIMIT]
    )
    shown = Sponsorship.objects.active().values("sponsor")
    sponsors = (
        Sponsor.objects.filter(pk__in=shown)
        .filter(_terms_q(terms, ["name", "about"]))
        .order_by("name")[:LIMIT]
    )
    profile_ids = set(
        Sponsorship.objects.active()
        .filter(tier__has_profile=True)
        .values_list("sponsor", flat=True)
    )
    results.sponsors = [(s, s.pk in profile_ids) for s in sponsors]
    from hub.models import Post

    results.hub = list(
        Post.objects.published()
        .filter(_terms_q(terms, ["title", "organisation", "summary", "location"]))
        .order_by("-published_at")[:LIMIT]
    )
    return results
