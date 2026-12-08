"""Organiser pages for Career Week: review projects (CW-08), pitch slots, awards."""

from __future__ import annotations

from django.contrib import messages
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.emails import queue_email
from core.permissions import require
from events.models import EventSeries

from .forms import AwardCategoryFormSet, NomineeFormSet, PitchSlotFormSet
from .models import AwardCategory, Nominee, PitchSlot, Project
from .permissions import can_manage_dinner, can_manage_fair, series_check


def _series(slug: str) -> EventSeries:
    return get_object_or_404(
        EventSeries.objects.select_related("fair_event", "dinner_event"), slug=slug
    )


@require(series_check(can_manage_fair))
def projects(request: HttpRequest, series_slug: str) -> HttpResponse:
    series = _series(series_slug)
    items = (
        Project.objects.filter(event=series.fair_event)
        .select_related("submitted_by")
        .order_by("status", "title")
    )
    return render(request, "programme/manage/projects.html", {"series": series, "projects": items})


@require_POST
@require(series_check(can_manage_fair))
def review_project(request: HttpRequest, series_slug: str, pk: int, decision: str) -> HttpResponse:
    series = _series(series_slug)
    project = get_object_or_404(Project, pk=pk, event=series.fair_event)
    status = {"accept": Project.Status.ACCEPTED, "reject": Project.Status.REJECTED}.get(decision)
    if status is None:
        messages.error(request, "Unknown decision.")
        return redirect("programme_manage:projects", series_slug=series.slug)
    with transaction.atomic():
        project.status = status
        project.reviewed_by = request.user
        project.review_note = request.POST.get("note", "").strip()[:1000]
        project.save(update_fields=["status", "reviewed_by", "review_note", "updated_at"])
        if project.submitted_by and project.submitted_by.email:
            queue_email(
                project.submitted_by.email,
                f"Your Career Fair project: {project.get_status_display().lower()}",
                "programme/emails/project_reviewed",
                {"project": project},
            )
    messages.success(request, f"“{project.title}” is now {project.get_status_display().lower()}.")
    return redirect("programme_manage:projects", series_slug=series.slug)


@require(series_check(can_manage_fair))
def pitch_slots(request: HttpRequest, series_slug: str) -> HttpResponse:
    series = _series(series_slug)
    fair = series.fair_event
    formset = PitchSlotFormSet(
        request.POST or None, queryset=PitchSlot.objects.filter(event=fair), prefix="slots"
    )
    accepted = Project.objects.filter(event=fair, status=Project.Status.ACCEPTED)
    for form in formset.forms:
        form.fields["project"].queryset = accepted
    if request.method == "POST" and formset.is_valid():
        with transaction.atomic():
            for slot in formset.save(commit=False):
                slot.event = fair
                slot.save()
            for slot in formset.deleted_objects:
                slot.delete()
        messages.success(request, "Pitching schedule saved.")
        return redirect("programme_manage:pitch_slots", series_slug=series.slug)
    return render(
        request,
        "programme/manage/formset_page.html",
        {
            "series": series,
            "formset": formset,
            "heading": "Pitching schedule",
            "intro": "One row per pitch slot (EAT). Only accepted projects can be assigned.",
        },
    )


@require(series_check(can_manage_dinner))
def award_categories(request: HttpRequest, series_slug: str) -> HttpResponse:
    series = _series(series_slug)
    dinner = series.dinner_event
    formset = AwardCategoryFormSet(
        request.POST or None, queryset=AwardCategory.objects.filter(event=dinner), prefix="cats"
    )
    if request.method == "POST" and formset.is_valid():
        with transaction.atomic():
            for cat in formset.save(commit=False):
                cat.event = dinner
                cat.save()
            for cat in formset.deleted_objects:
                cat.delete()
        messages.success(request, "Award categories saved.")
        return redirect("programme_manage:awards", series_slug=series.slug)
    return render(
        request,
        "programme/manage/awards.html",
        {
            "series": series,
            "formset": formset,
            "categories": AwardCategory.objects.filter(event=dinner),
        },
    )


@require(series_check(can_manage_dinner))
def nominees(request: HttpRequest, series_slug: str, pk: int) -> HttpResponse:
    series = _series(series_slug)
    category = get_object_or_404(AwardCategory, pk=pk, event=series.dinner_event)
    formset = NomineeFormSet(
        request.POST or None, queryset=Nominee.objects.filter(category=category), prefix="noms"
    )
    accepted = Project.objects.filter(event=series.fair_event, status=Project.Status.ACCEPTED)
    for form in formset.forms:
        form.fields["project"].queryset = accepted
    if request.method == "POST" and formset.is_valid():
        with transaction.atomic():
            for nominee in formset.save(commit=False):
                nominee.category = category
                nominee.save()
            for nominee in formset.deleted_objects:
                nominee.delete()
        messages.success(request, f"Nominees for {category.name} saved.")
        return redirect("programme_manage:awards", series_slug=series.slug)
    return render(
        request,
        "programme/manage/formset_page.html",
        {
            "series": series,
            "formset": formset,
            "heading": f"Nominees: {category.name}",
            "intro": "Tick “Is winner” to show a winner on the Dinner page. Nominees appear once "
            "the category is published.",
            "back_url": "programme_manage:awards",
        },
    )


@require(series_check(can_manage_fair))
def exhibitors(request: HttpRequest, series_slug: str) -> HttpResponse:
    from sponsors.forms import ExhibitorFormSet
    from sponsors.models import Exhibitor

    series = _series(series_slug)
    fair = series.fair_event
    formset = ExhibitorFormSet(
        request.POST or None, queryset=Exhibitor.objects.filter(event=fair), prefix="ex"
    )
    if request.method == "POST" and formset.is_valid():
        with transaction.atomic():
            for exhibitor in formset.save(commit=False):
                exhibitor.event = fair
                exhibitor.save()
            for exhibitor in formset.deleted_objects:
                exhibitor.delete()
        messages.success(request, "Exhibitors saved.")
        return redirect("programme_manage:exhibitors", series_slug=series.slug)
    return render(
        request,
        "programme/manage/formset_page.html",
        {
            "series": series,
            "formset": formset,
            "heading": "Career Fair exhibitors",
            "intro": "Company, booth and roles on offer (one per line). Link a sponsor if they also sponsor.",
        },
    )
