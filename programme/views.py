"""Career Week public pages (CW-01..CW-10) and generic series pages."""

from __future__ import annotations

from django.contrib import messages
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django_ratelimit.decorators import ratelimit

from archive.context import series_gallery
from core.pageviews import record_view
from core.permissions import require, signed_in
from core.sharing import og_context, share_links
from events.calendar import countdown_text
from events.models import EventSeries
from sponsors.models import Exhibitor

from . import progress
from .context import career_week_context
from .forms import ProjectFilterForm, ProjectForm
from .models import AwardCategory, PitchSlot, Project
from .permissions import can_edit_own_project, can_view_project


def _career_week(series_slug: str) -> EventSeries:
    return get_object_or_404(
        EventSeries.objects.select_related("fair_event", "dinner_event"),
        slug=series_slug,
        kind=EventSeries.Kind.CAREER_WEEK,
    )


def _series_image(series: EventSeries) -> str:
    return series.hero_image.url if series.hero_image else ""


def series_page(request: HttpRequest, series_slug: str) -> HttpResponse:
    series = get_object_or_404(EventSeries, slug=series_slug)
    if series.kind == EventSeries.Kind.FOOTBALL and hasattr(series, "tournament"):
        return redirect(series.tournament)
    if series.kind != EventSeries.Kind.CAREER_WEEK:
        return generic_series(request, series)
    now = timezone.now()
    record_view(request, series)
    ctx = career_week_context(series, "overview", now)
    up_next = ctx["series_up_next"]
    timeline = [e for e in (ctx["fair"], ctx["dinner"]) if e is not None]
    ctx.update(
        timeline=timeline,
        up_next_countdown=countdown_text(up_next.starts_at, now) if up_next else "",
        sponsorship=progress.sponsorship_progress(series),
        contributions=progress.contribution_progress(series),
        winners=_winners(ctx["dinner"]) if ctx["is_recap"] else [],
        gallery=series_gallery(series) if ctx["is_recap"] else [],
        share=share_links(series.get_absolute_url(), series.name),
        **og_context(series.name, series.description[:200], _series_image(series)),
    )
    return render(request, "programme/overview.html", ctx)


def _winners(dinner) -> list[tuple[AwardCategory, list]]:
    if dinner is None:
        return []
    categories = dinner.award_categories.prefetch_related("nominees__project")
    return [(c, c.winners) for c in categories if c.winners]


def generic_series(request: HttpRequest, series: EventSeries) -> HttpResponse:
    now = timezone.now()
    events = series.public_events().order_by("starts_at")
    return render(
        request,
        "programme/generic_series.html",
        {
            "series": series,
            "upcoming": [e for e in events if not e.has_ended(now)],
            "past": [e for e in events if e.has_ended(now)][::-1],
            "share": share_links(series.get_absolute_url(), series.name),
            **og_context(series.name, series.description[:200], _series_image(series)),
        },
    )


def fair(request: HttpRequest, series_slug: str) -> HttpResponse:
    series = _career_week(series_slug)
    ctx = career_week_context(series, "fair", event=series.fair_event)
    event = ctx["fair"]
    if event is None:
        raise Http404
    form = ProjectFilterForm(request.GET or None)
    projects = event.projects.accepted().select_related("pitch_slot")
    chosen = form.cleaned_data["programme"] if form.is_valid() else ""
    if chosen:
        projects = projects.filter(programme=chosen)
    ctx.update(
        event=event,
        filter_form=form,
        chosen_programme=chosen,
        projects=list(projects),
        pitch_slots=list(
            PitchSlot.objects.filter(event=event)
            .select_related("project")
            .filter(project__status=Project.Status.ACCEPTED)
        ),
        exhibitors_teaser=list(Exhibitor.objects.filter(event=event)[:6]),
        exhibitor_count=Exhibitor.objects.filter(event=event).count(),
        can_submit=not event.has_ended(),
        share=share_links(request.path, f"{event.title}: projects and pitching"),
        **og_context(
            event.title, event.summary, event.cover_image.url if event.cover_image else ""
        ),
    )
    return render(request, "programme/fair.html", ctx)


def exhibitors(request: HttpRequest, series_slug: str) -> HttpResponse:
    series = _career_week(series_slug)
    ctx = career_week_context(series, "fair")
    event = ctx["fair"]
    if event is None:
        raise Http404
    query = request.GET.get("q", "")[:100]
    ctx.update(
        event=event,
        query=query,
        exhibitors=list(
            Exhibitor.objects.filter(event=event).search(query).select_related("sponsor")
        ),
        **og_context(f"Exhibitors · {event.title}", event.summary),
    )
    return render(request, "programme/exhibitors.html", ctx)


def dinner(request: HttpRequest, series_slug: str) -> HttpResponse:
    from events.calendar import countdown_parts

    series = _career_week(series_slug)
    ctx = career_week_context(series, "dinner", event=series.dinner_event)
    event = ctx["dinner"]
    if event is None:
        raise Http404
    flyers = list(event.flyers.all())
    # The first flyer is the poster; any flyer labelled for instalments sits with the tickets.
    instalments = next((f for f in flyers if "instal" in f.label.lower()), None)
    poster = next((f for f in flyers if f is not instalments), None)
    ctx.update(
        event=event,
        categories=list(event.award_categories.prefetch_related("nominees__project")),
        poster=poster,
        instalments_flyer=instalments,
        evening=list(event.programme_items.all()),
        days_to_go=(countdown_parts(event.starts_at, timezone.now()) or (0,))[0],
        share=share_links(request.path, event.title),
        **og_context(
            event.title, event.summary, event.cover_image.url if event.cover_image else ""
        ),
    )
    return render(request, "programme/dinner.html", ctx)


def get_involved(request: HttpRequest, series_slug: str) -> HttpResponse:
    from sponsors.forms import SponsorEnquiryForm

    series = _career_week(series_slug)
    ctx = career_week_context(series, "get_involved")
    ctx.update(
        enquiry_form=SponsorEnquiryForm(),
        share=share_links(request.path, f"Get involved: {series.name}"),
        **og_context(f"Get involved · {series.name}", "Buy a ticket, donate or exhibit."),
    )
    return render(request, "programme/get_involved.html", ctx)


def project_detail(request: HttpRequest, slug: str) -> HttpResponse:
    project = get_object_or_404(Project.objects.select_related("event__series"), slug=slug)
    if not can_view_project(request.user, project):
        raise Http404
    if project.status == Project.Status.ACCEPTED:
        record_view(request, project)
    series = project.event.series
    ctx = (
        career_week_context(series, "fair")
        if series and series.kind == EventSeries.Kind.CAREER_WEEK
        else {}
    )
    ctx.update(
        base_template="programme/series_base.html" if ctx else "core/base.html",
        project=project,
        is_preview=project.status != Project.Status.ACCEPTED,
        can_edit=can_edit_own_project(request.user, project),
        nominations=list(
            project.nominations.select_related("category").filter(category__nominees_published=True)
        ),
        share=share_links(project.get_absolute_url(), f"{project.title} by {project.team_name}"),
        **og_context(
            project.title,
            project.summary[:200],
            project.image.url if project.image else "",
            "article",
        ),
    )
    return render(request, "programme/project_detail.html", ctx)


@require(signed_in)
@ratelimit(key="user_or_ip", rate="10/h", method="POST", block=True)
def submit_project(request: HttpRequest, series_slug: str) -> HttpResponse:
    series = _career_week(series_slug)
    ctx = career_week_context(series, "fair")
    event = ctx["fair"]
    if event is None or event.has_ended():
        raise Http404
    form = ProjectForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        project = form.save(commit=False)
        project.event = event
        project.submitted_by = request.user
        project.save()
        messages.success(
            request, "Thanks! Your project was submitted. The organisers will review it."
        )
        return redirect("programme:submit_project", series_slug=series.slug)
    ctx.update(
        event=event,
        form=form,
        my_projects=list(Project.objects.filter(event=event, submitted_by=request.user)),
    )
    return render(request, "programme/project_form.html", ctx)


@require(signed_in)
@ratelimit(key="user_or_ip", rate="30/h", method="POST", block=True)
def edit_project(request: HttpRequest, slug: str) -> HttpResponse:
    project = get_object_or_404(Project.objects.select_related("event__series"), slug=slug)
    if not can_edit_own_project(request.user, project):
        raise Http404
    form = ProjectForm(request.POST or None, request.FILES or None, instance=project)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your project was updated.")
        return redirect(project.get_absolute_url())
    ctx = career_week_context(project.event.series, "fair")
    ctx.update(event=project.event, form=form, project=project, my_projects=[])
    return render(request, "programme/project_form.html", ctx)
