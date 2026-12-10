"""Super-admin pages inside the admin area: people and roles, the activity log, and emails
that could not be sent. Money stays with the Treasurers; role changes are audited by
accounts.signals; everything else here writes its own AuditLog entry."""

from __future__ import annotations

from datetime import datetime, time
from typing import Any

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.models import Group
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, QuerySet
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import User
from accounts.roles import Role, is_super_admin
from core.audit import audit
from core.models import AuditLog, EmailOutbox
from core.permissions import require

ROLE_CHOICES = [(r.value, r.value) for r in Role]
ROLE_HELP = {
    Role.ORGANISER.value: "creates and runs their own events",
    Role.TREASURER.value: "all money pages; organiser rights too",
    Role.APPROVER.value: "publishes or rejects submitted events",
}


def super_admin(user: Any, **_: Any) -> bool:
    return is_super_admin(user)


# --- People and roles -----------------------------------------------------------------------


class PersonForm(forms.Form):
    roles = forms.MultipleChoiceField(
        choices=ROLE_CHOICES, required=False, widget=forms.CheckboxSelectMultiple
    )
    is_active = forms.BooleanField(
        label="Can sign in", required=False, help_text="Untick to lock the account at once."
    )


class InviteForm(PersonForm):
    full_name = forms.CharField(max_length=150)
    email = forms.EmailField()

    field_order = ["full_name", "email", "roles"]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        del self.fields["is_active"]

    def clean_email(self) -> str:
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Someone already has an account with this email.")
        return email


def _roles_of(user: User) -> list[str]:
    return sorted(g.name for g in user.groups.all())


def _active_treasurers() -> QuerySet[User]:
    return User.objects.filter(is_active=True, groups__name=Role.TREASURER.value).distinct()


def _check_change(actor: User, person: User, roles: set[str], active: bool) -> str | None:
    """Return why a change is refused, or None."""
    if person == actor and not active:
        return "You can't lock your own account."
    if person.is_superuser and not active:
        return "A Super-admin can't be locked here. Hand over first (docs/HANDOVER.md)."
    was_treasurer = Role.TREASURER.value in _roles_of(person) and person.is_active
    stays_treasurer = Role.TREASURER.value in roles and active
    if was_treasurer and not stays_treasurer and _active_treasurers().count() <= 1:
        return "This is the only Treasurer. Give someone else the role first."
    return None


def _apply_roles(person: User, roles: set[str]) -> None:
    current = set(_roles_of(person))
    add = [Group.objects.get_or_create(name=n)[0] for n in roles - current]
    remove = list(Group.objects.filter(name__in=(current - roles) & {r.value for r in Role}))
    if add:
        person.groups.add(*add)  # audited by accounts.signals
    if remove:
        person.groups.remove(*remove)


@require(super_admin)
def people(request: HttpRequest) -> HttpResponse:
    q = request.GET.get("q", "").strip()
    role = request.GET.get("role", "")
    users = User.objects.prefetch_related("groups").order_by("-is_superuser", "full_name", "email")
    if q:
        users = users.filter(Q(full_name__icontains=q) | Q(email__icontains=q))
    if role == "super":
        users = users.filter(is_superuser=True)
    elif role == "none":
        users = users.filter(is_superuser=False, groups__isnull=True)
    elif role in {r.value for r in Role}:
        users = users.filter(groups__name=role)
    page = Paginator(users.distinct(), 50).get_page(request.GET.get("page"))
    return render(
        request,
        "core/manage/admin/people.html",
        {"page": page, "q": q, "role": role, "roles": [r.value for r in Role]},
    )


@require(super_admin)
def person(request: HttpRequest, pk: int) -> HttpResponse:
    person = get_object_or_404(User, pk=pk)
    initial = {"roles": _roles_of(person), "is_active": person.is_active}
    form = PersonForm(request.POST if request.method == "POST" else None, initial=initial)
    if request.method == "POST" and form.is_valid():
        roles = set(form.cleaned_data["roles"])
        active = form.cleaned_data["is_active"]
        problem = _check_change(request.user, person, roles, active)
        if problem:
            form.add_error(None, problem)
        else:
            with transaction.atomic():
                _apply_roles(person, roles)
                if active != person.is_active:
                    person.is_active = active
                    person.save(update_fields=["is_active", "updated_at"])
                    audit(
                        request.user,
                        "user.unlocked" if active else "user.locked",
                        person,
                        changes={"email": person.email},
                    )
            messages.success(request, f"Saved {person.full_name or person.email}.")
            return redirect("core:people")
    history = AuditLog.objects.filter(
        object_type="accounts.user", object_id=str(person.pk)
    ).select_related("actor")[:20]
    return render(
        request,
        "core/manage/admin/person.html",
        {"person": person, "form": form, "role_help": ROLE_HELP, "history": history},
    )


@require(super_admin)
def invite(request: HttpRequest) -> HttpResponse:
    form = InviteForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        from accounts.forms import OutboxPasswordResetForm

        with transaction.atomic():
            person = User(
                email=form.cleaned_data["email"], full_name=form.cleaned_data["full_name"]
            )
            person.set_unusable_password()
            person.save()
            _apply_roles(person, set(form.cleaned_data["roles"]))
            audit(request.user, "user.invited", person, changes={"email": person.email})
        # The "set your password" link: Django's reset flow, sent through the outbox.
        reset = OutboxPasswordResetForm({"email": person.email})
        reset.is_valid()
        reset.get_users = lambda email: [person]  # unusable password: Django skips them otherwise
        reset.save(
            request=request,
            use_https=request.is_secure(),
            subject_template_name="accounts/invite_subject.txt",
            email_template_name="accounts/invite_email.txt",
        )
        messages.success(request, f"Invited {person.email}. They get a link to set a password.")
        return redirect("core:people")
    return render(request, "core/manage/admin/invite.html", {"form": form, "role_help": ROLE_HELP})


# --- Activity log ---------------------------------------------------------------------------

AREAS = {
    "money": ("offline_payment", "payment", "order", "donation", "refund", "sponsorship"),
    "events": ("event", "announcement", "programme", "project"),
    "people": ("role", "user"),
    "elections": ("election", "candidate", "result"),
    "football": ("match", "team", "tournament"),
}


def _parse_day(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


@require(super_admin)
def activity(request: HttpRequest) -> HttpResponse:
    entries = AuditLog.objects.select_related("actor")
    area = request.GET.get("area", "")
    if area in AREAS:
        cond = Q()
        for prefix in AREAS[area]:
            cond |= Q(action__startswith=prefix)
        entries = entries.filter(cond)
    who = request.GET.get("who", "").strip()
    if who:
        entries = entries.filter(
            Q(actor__email__icontains=who) | Q(actor__full_name__icontains=who)
        )
    tz = timezone.get_current_timezone()
    start = _parse_day(request.GET.get("from", ""))
    end = _parse_day(request.GET.get("to", ""))
    if start:
        entries = entries.filter(at__gte=datetime.combine(start.date(), time.min, tz))
    if end:
        entries = entries.filter(at__lte=datetime.combine(end.date(), time.max, tz))
    page = Paginator(entries, 50).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(
        request,
        "core/manage/admin/activity.html",
        {"page": page, "areas": list(AREAS), "f": request.GET, "qs": params.urlencode()},
    )


# --- Emails that could not be sent ----------------------------------------------------------


def failed_emails() -> QuerySet[EmailOutbox]:
    return EmailOutbox.objects.filter(sent_at__isnull=True, attempts__gt=0).exclude(last_error="")


@require(super_admin)
def emails(request: HttpRequest) -> HttpResponse:
    rows = failed_emails().order_by("-updated_at")[:200]
    waiting = EmailOutbox.objects.filter(sent_at__isnull=True, attempts=0).count()
    return render(
        request,
        "core/manage/admin/emails.html",
        {"rows": rows, "waiting": waiting, "max_attempts": settings.EMAIL_OUTBOX_MAX_ATTEMPTS},
    )


@require(super_admin)
@require_POST
def email_retry(request: HttpRequest, pk: int) -> HttpResponse:
    from core.emails import deliver

    message = get_object_or_404(EmailOutbox, pk=pk, sent_at__isnull=True)
    ok = deliver(message.pk)
    audit(request.user, "email.retried", message, changes={"sent": ok})
    if ok:
        messages.success(request, "Sent.")
    else:
        messages.error(request, "Still failing. Check the error below and the email settings.")
    return redirect("core:emails")


# --- Site images ------------------------------------------------------------------------------

# Every picture on the site, by where it shows. Each lives in the database, so the Super-admin
# adds, replaces and deletes them here (through the Django admin forms, which already check
# file type, size and alt text and strip EXIF) without touching code. (user request 2026-12-10)
IMAGE_SLOTS: list[tuple[str, str, str, str, str]] = [
    # (heading, where it shows, "app_label.Model", image field, alt-text field)
    (
        "Home slideshow",
        "The big photos at the top of the home page.",
        "core.HeroSlide",
        "image",
        "alt_text",
    ),
    (
        "Series banners",
        "Top photo of Career Week, Football and other series pages.",
        "events.EventSeries",
        "hero_image",
        "hero_image_alt",
    ),
    (
        "Event covers",
        "The picture on each event card and event page.",
        "events.Event",
        "cover_image",
        "cover_image_alt",
    ),
    ("Flyers", "Posters shown on event pages.", "events.Flyer", "image", "alt_text"),
    (
        "News photos",
        "Pictures on announcements and the news list.",
        "events.Announcement",
        "image",
        "image_alt",
    ),
    ("Gallery", "Photos of past events and series.", "archive.GalleryImage", "image", "alt_text"),
    (
        "Partner logos",
        "Logos on the partners page and event pages.",
        "sponsors.Sponsor",
        "logo",
        "name",
    ),
    ("Team logos", "Football team badges.", "football.Team", "logo", "name"),
    ("Project photos", "Career Fair project pictures.", "programme.Project", "image", "title"),
]


@require(super_admin)
def images(request: HttpRequest) -> HttpResponse:
    from django.apps import apps
    from django.urls import NoReverseMatch, reverse

    from core.models import SiteSettings

    def admin_url(model: Any, action: str, *args: Any) -> str | None:
        try:
            return reverse(
                f"admin:{model._meta.app_label}_{model._meta.model_name}_{action}", args=args
            )
        except NoReverseMatch:
            return None

    sections = []
    for heading, where, label, field, alt in IMAGE_SLOTS:
        model = apps.get_model(label)
        if not any(f.name == alt for f in model._meta.get_fields()):
            alt = field
        qs = model.objects.exclude(**{field: ""}).exclude(**{f"{field}__isnull": True})
        items = []
        for obj in qs.order_by("-pk")[:12]:
            # News photos have no admin page of their own: they are edited on their event.
            edit = admin_url(model, "change", obj.pk) or (
                admin_url(obj.event, "change", obj.event_id) if hasattr(obj, "event") else None
            )
            items.append(
                {
                    "url": getattr(obj, field).url,
                    "alt": getattr(obj, alt, "") if alt != field else "",
                    "name": str(obj),
                    "edit": edit,
                    "delete": admin_url(model, "delete", obj.pk),
                }
            )
        sections.append(
            {
                "heading": heading,
                "where": where,
                "count": qs.count(),
                "items": items,
                "add": admin_url(model, "add"),
                "all": admin_url(model, "changelist"),
            }
        )
    site = SiteSettings.load()
    return render(
        request,
        "core/manage/admin/images.html",
        {
            "heading": "Site images",
            "sections": sections,
            "logo": site.brand_logo.url if site.brand_logo else None,
            "logo_edit": admin_url(SiteSettings, "change", site.pk),
        },
    )
