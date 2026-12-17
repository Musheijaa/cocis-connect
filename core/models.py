from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from django.conf import settings
from django.db import models
from django.utils.text import slugify

from .branding import validate_brand_colour, validate_hex_colour, validate_highlight_colour
from .images import HERO_QUALITY, HERO_WIDTHS, make_renditions
from .validators import validate_image_upload


class TimeStampedModel(models.Model):
    """Every model in the project gets created_at and updated_at (spec §5)."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


def unique_slug(instance: models.Model, value: str, max_length: int = 80) -> str:
    base = slugify(value)[: max_length - 6] or "item"
    slug, n = base, 2
    model = type(instance)
    while model.objects.filter(slug=slug).exclude(pk=instance.pk).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


class ImageRenditionsMixin(models.Model):
    """Regenerates WebP renditions when one of IMAGE_FIELDS changes.

    IMAGE_FIELDS maps image field name -> renditions JSON field name.
    """

    IMAGE_FIELDS: dict[str, str] = {}
    # Fields shown full-screen get wider, higher-quality copies (core.images.HERO_WIDTHS).
    HERO_IMAGE_FIELDS: frozenset[str] = frozenset()

    class Meta:
        abstract = True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Read raw values so deferred fields don't trigger queries.
        self._original_images = {
            f: getattr(self.__dict__.get(f), "name", self.__dict__.get(f))
            for f in self.IMAGE_FIELDS
        }

    def save(self, *args: Any, **kwargs: Any) -> None:
        super().save(*args, **kwargs)
        changed = []
        for field, renditions_field in self.IMAGE_FIELDS.items():
            current = getattr(self, field)
            if current.name != self._original_images.get(field):
                setattr(self, renditions_field, self.make_renditions_for(field))
                changed.append(renditions_field)
                self._original_images[field] = current.name
        if changed:
            super().save(update_fields=changed)

    def make_renditions_for(self, field: str) -> dict[str, str]:
        current = getattr(self, field)
        if not current:
            return {}
        if field in self.HERO_IMAGE_FIELDS:
            return make_renditions(current, HERO_WIDTHS, HERO_QUALITY)
        return make_renditions(current)


class SiteSettings(ImageRenditionsMixin, TimeStampedModel):
    """Singleton (pk=1) for values the committee changes without a code release."""

    IMAGE_FIELDS = {
        "hub_hero_image": "hub_hero_renditions",
        "about_hero_image": "about_hero_renditions",
    }
    HERO_IMAGE_FIELDS = frozenset({"hub_hero_image", "about_hero_image"})

    site_name = models.CharField(max_length=100, default="CoCIS Connect")
    organiser_name = models.CharField(
        "organisers",
        max_length=120,
        default="CoCIS Organising Committee",
        help_text='Shown as "Organised by" on every event page.',
    )
    tagline = models.CharField(
        max_length=200, default="Every CoCIS student event, in one place.", blank=True
    )
    hero_headline = models.CharField(
        "home page headline",
        max_length=80,
        default="Where CoCIS comes together.",
        help_text="The first words on the home page: what the site is for, in a few words.",
    )
    hero_intro = models.CharField(
        "home page intro",
        max_length=220,
        default=(
            "One home for every CoCIS student event: Career Week, the football tournament, "
            "student elections and more. See what's on, get involved and stay connected."
        ),
        help_text="One or two short sentences under the headline.",
    )
    mission = models.TextField(
        "our mission",
        blank=True,
        default=(
            "To make every CoCIS student event easy to find, join and remember, so no student "
            "misses out and partners can see what the college is doing."
        ),
        help_text="Shown on the About page.",
    )
    vision = models.TextField(
        "our vision",
        blank=True,
        default=(
            "A connected CoCIS where students, lecturers, alumni and industry come together "
            "around everything the college does, carried forward by each graduating class."
        ),
        help_text="Shown on the About page.",
    )
    contact_email = models.EmailField(default="events@example.com")
    facebook_url = models.URLField(blank=True)
    x_url = models.URLField("X (Twitter) URL", blank=True)
    instagram_url = models.URLField(blank=True)
    linkedin_url = models.URLField(blank=True)
    whatsapp_url = models.URLField("WhatsApp channel URL", blank=True)
    tiktok_url = models.URLField("TikTok URL", blank=True)
    hub_group_url = models.URLField(
        "Student Hub group link",
        blank=True,
        help_text="Invite link to the Student Hub group (e.g. WhatsApp). Shown as 'Join the "
        "group' on the Student Hub page.",
    )
    featured_series = models.ForeignKey(
        "events.EventSeries",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="Shown as the hero on the home page and preferred by Up next. "
        "Elections can't be featured (neutrality).",
        limit_choices_to=~models.Q(kind="elections"),
    )

    # Feature switches (§12 placeholders)
    branding_enabled = models.BooleanField(
        default=False,
        help_text="Show CoCIS / Makerere branding. Keep off until the College approves its use.",
    )
    organisation_name = models.CharField(
        max_length=150,
        default="College of Computing and Information Sciences, Makerere University",
        help_text="Shown under the site name and in the footer when branding is on.",
    )
    brand_primary = models.CharField(
        max_length=7,
        blank=True,
        validators=[validate_brand_colour],
        help_text="Main colour as #RRGGBB, used when branding is on (headers, buttons). "
        "Must be dark enough for white text (WCAG AA). Empty: neutral blue.",
    )
    brand_accent = models.CharField(
        max_length=7,
        blank=True,
        validators=[validate_hex_colour],
        help_text="Accent colour as #RRGGBB for stripes and highlights. Empty: neutral amber.",
    )
    brand_dark = models.CharField(
        max_length=7,
        blank=True,
        validators=[validate_brand_colour],
        help_text="Dark colour as #RRGGBB for the top bar and footer. Empty: a dark shade "
        "of the main colour.",
    )
    brand_highlight = models.CharField(
        max_length=7,
        blank=True,
        validators=[validate_highlight_colour],
        help_text="Highlight colour as #RRGGBB for call-to-action buttons (e.g. Grab your ticket), with "
        "dark text on it. Must be light enough for dark text (WCAG AA). Empty: neutral yellow.",
    )
    brand_logo = models.ImageField(
        upload_to="branding/",
        blank=True,
        validators=[validate_image_upload],
        help_text="Official logo, used only when branding is on and the College has approved it.",
    )
    brand_logo_alt = models.CharField(max_length=150, blank=True, help_text="Required with a logo.")
    hub_hero_image = models.ImageField(
        "Student Hub banner photo",
        upload_to="site/",
        blank=True,
        validators=[validate_image_upload],
        help_text="Background of the Student Hub banner. A wide photo of students works best.",
    )
    hub_hero_image_alt = models.CharField(
        "Student Hub banner description", max_length=150, blank=True
    )
    hub_hero_renditions = models.JSONField(default=dict, blank=True, editable=False)
    about_hero_image = models.ImageField(
        "About page banner photo",
        upload_to="site/",
        blank=True,
        validators=[validate_image_upload],
        help_text="Background of the About page banner.",
    )
    about_hero_image_alt = models.CharField("About banner description", max_length=150, blank=True)
    about_hero_renditions = models.JSONField(default=dict, blank=True, editable=False)
    contact_phone = models.CharField(max_length=40, blank=True)
    postal_address = models.CharField(max_length=200, blank=True, help_text="Shown in the footer.")
    about = models.TextField(
        "about the site",
        blank=True,
        help_text="Shown on the About page; the first paragraph also appears on the home page. "
        "Blank lines start new paragraphs.",
    )
    programmes = models.TextField(
        default="BSc Computer Science\nBSc Software Engineering\n"
        "Bachelor of Information Technology\n"
        "Bachelor of Information Systems and Technology\n"
        "Bachelor of Library and Information Science\n"
        "Bachelor of Records and Archives Management",
        help_text="CoCIS programmes, one per line. Used in forms and filters.",
    )

    class Meta:
        verbose_name = "site settings"
        verbose_name_plural = "site settings"

    def __str__(self) -> str:
        return "Site settings"

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.pk = 1
        if self._state.adding:
            existing = (
                SiteSettings.objects.filter(pk=1).values_list("created_at", flat=True).first()
            )
            if existing is not None:
                self.created_at = existing
                self._state.adding = False
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        return (0, {})  # the singleton is never deleted

    def clean(self) -> None:
        from django.core.exceptions import ValidationError

        if self.featured_series_id and self.featured_series.kind == "elections":
            raise ValidationError({"featured_series": "Elections are never featured (neutrality)."})
        if self.brand_logo and not self.brand_logo_alt.strip():
            raise ValidationError({"brand_logo_alt": "Describe the logo for screen readers."})
        if self.hub_hero_image and not self.hub_hero_image_alt.strip():
            raise ValidationError({"hub_hero_image_alt": "Describe the photo for screen readers."})
        if self.about_hero_image and not self.about_hero_image_alt.strip():
            raise ValidationError(
                {"about_hero_image_alt": "Describe the photo for screen readers."}
            )

    @property
    def featured(self):
        """The featured series, except an elections series (EL-04: never featured)."""
        series = self.featured_series
        return None if series is None or series.kind == "elections" else series

    @property
    def social_links(self) -> list[tuple[str, str, str]]:
        """(icon name, url, label) for each social account that is set."""
        links = [
            ("x", self.x_url, "X"),
            ("tiktok", self.tiktok_url, "TikTok"),
            ("instagram", self.instagram_url, "Instagram"),
            ("facebook", self.facebook_url, "Facebook"),
            ("linkedin", self.linkedin_url, "LinkedIn"),
            ("whatsapp", self.whatsapp_url, "WhatsApp"),
        ]
        return [link for link in links if link[1]]

    @property
    def social_accounts(self) -> list[tuple[str, str, str, str]]:
        """(icon name, url, label, handle) for the Contact page, e.g. ("x", url, "X",
        "@CgcMakCoCIS"). The handle is the last part of the address."""
        accounts = []
        for icon, url, label in self.social_links:
            handle = urlsplit(url).path.strip("/").split("/")[-1] if url else ""
            if handle and icon in ("x", "instagram") and not handle.startswith("@"):
                handle = "@" + handle
            accounts.append((icon, url, label, handle or url))
        return accounts

    @property
    def monogram(self) -> str:
        """Two-letter mark used in place of a logo (neutral branding)."""
        return "".join(word[0] for word in self.site_name.split()[:2]).upper() or "E"

    @property
    def show_brand_logo(self) -> bool:
        return bool(self.branding_enabled and self.brand_logo)

    @classmethod
    def load(cls) -> SiteSettings:
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def programme_list(self) -> list[str]:
        return [line.strip() for line in self.programmes.splitlines() if line.strip()]


class AuditLog(models.Model):
    """Append-only record of changes to payments, roles and event status (spec §4)."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_entries",
    )
    action = models.CharField(max_length=100)
    object_type = models.CharField(max_length=100)
    object_id = models.CharField(max_length=64)
    changes = models.JSONField(default=dict, blank=True)
    at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-at"]
        indexes = [models.Index(fields=["object_type", "object_id"])]

    def __str__(self) -> str:
        return f"{self.at:%Y-%m-%d %H:%M} {self.action} {self.object_type}#{self.object_id}"


class EmailOutbox(TimeStampedModel):
    """DB-backed email queue with retry (NFR-06)."""

    to = models.JSONField(help_text="List of recipient addresses.")
    subject = models.CharField(max_length=255)
    body_text = models.TextField()
    body_html = models.TextField(blank=True)
    attachments = models.JSONField(
        default=list, blank=True, help_text="List of {filename, mimetype, content_b64}."
    )
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True, db_index=True)
    last_error = models.TextField(blank=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "queued email"
        verbose_name_plural = "email outbox"

    def __str__(self) -> str:
        return f"{self.subject} → {', '.join(self.to)}"


class PageView(models.Model):
    """FR-15: a per-day counter per page object. No cookies, IPs or user data (no tracking)."""

    object_type = models.CharField(max_length=40)
    object_id = models.PositiveBigIntegerField()
    date = models.DateField()
    count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["object_type", "object_id", "date"], name="pageview_one_row_per_day"
            )
        ]

    def __str__(self) -> str:
        return f"{self.object_type}:{self.object_id} {self.date} = {self.count}"


def validate_link(value: str) -> None:
    """A path on this site (/events/...) or a full http(s) address."""
    from django.core.exceptions import ValidationError
    from django.core.validators import URLValidator

    if value.startswith("/") and not value.startswith("//"):
        return
    try:
        URLValidator(schemes=["http", "https"])(value)
    except ValidationError:
        raise ValidationError(
            "Enter a page on this site starting with / or a full https:// address."
        ) from None


class HeroSlide(ImageRenditionsMixin, TimeStampedModel):
    """A photo in the home page slideshow. Managed by the Super-admin in the admin."""

    IMAGE_FIELDS = {"image": "renditions"}
    HERO_IMAGE_FIELDS = frozenset({"image"})

    image = models.ImageField(upload_to="slides/", validators=[validate_image_upload])
    alt_text = models.CharField(
        max_length=200, help_text="Describe the photo for screen readers (required)."
    )
    caption = models.CharField(
        "title",
        max_length=120,
        blank=True,
        help_text="Shown on the photo, e.g. the event. Empty: the photo description is used.",
    )
    description = models.CharField(
        max_length=220,
        blank=True,
        help_text="Optional: one or two short sentences under the title.",
    )
    link_url = models.CharField(
        "Read more link",
        max_length=300,
        blank=True,
        validators=[validate_link],
        help_text="Optional: a page on this site (e.g. /events/career-fair-2027/) or a full "
        "https:// address. Shows a 'Read more' button.",
    )
    credit = models.CharField(
        max_length=200,
        blank=True,
        help_text="Photographer and licence if the photo isn't yours, e.g. 'Photo: A. Name, CC BY-SA 4.0'.",
    )
    credit_url = models.URLField(
        "credit link", blank=True, help_text="Where the photo and licence are published."
    )
    order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField("show on the home page", default=True)
    renditions = models.JSONField(default=dict, blank=True, editable=False)

    class Meta:
        ordering = ["order", "pk"]
        verbose_name = "home page slide"

    def __str__(self) -> str:
        return self.caption or self.alt_text

    @property
    def title(self) -> str:
        """The words on the photo: the title, or the photo description when there is none."""
        return self.caption or self.alt_text


class Question(TimeStampedModel):
    """A frequently asked question, for one series (shown on its page) or the whole site
    (shown on the About page). Edited by the Super-admin in the admin."""

    series = models.ForeignKey(
        "events.EventSeries",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="questions",
        help_text="Empty: a general question for the About page.",
    )
    question = models.CharField(max_length=200)
    answer = models.TextField(help_text="Blank lines start new paragraphs.")
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "pk"]
        verbose_name = "FAQ"
        verbose_name_plural = "FAQs"

    def __str__(self) -> str:
        return self.question


class ContactMessage(TimeStampedModel):
    """A message sent from the Contact us page. The committee is emailed; the message is kept
    here (Django admin) so nothing is lost while email is off."""

    name = models.CharField(max_length=150)
    email = models.EmailField()
    subject = models.CharField(max_length=150)
    message = models.TextField(max_length=3000)
    handled = models.BooleanField(default=False)

    class Meta:
        ordering = ["handled", "-created_at"]

    def __str__(self) -> str:
        return f"{self.subject} ({self.name})"
