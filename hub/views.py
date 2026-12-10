"""Student Hub public pages: /hub/ and /hub/<slug>/."""

from __future__ import annotations

from datetime import timedelta

from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from core.sharing import og_context, share_links

from .models import CLOSING_SOON_DAYS, Post
from .permissions import can_edit_post

PER_PAGE = 12


def _search(qs, query: str):
    for term in query.split()[:6]:
        qs = qs.filter(
            Q(title__icontains=term)
            | Q(organisation__icontains=term)
            | Q(summary__icontains=term)
            | Q(location__icontains=term)
            | Q(who_for__icontains=term)
        )
    return qs


def index(request: HttpRequest) -> HttpResponse:
    today = timezone.localdate()
    kind = request.GET.get("kind", "")
    if kind not in Post.Kind.values:
        kind = ""
    query = " ".join(request.GET.get("q", "").split())[:100]
    show_closed = request.GET.get("show") == "closed"

    published = Post.objects.published()
    open_posts = published.open(today)
    counts = dict(open_posts.values_list("kind").annotate(n=Count("pk")))
    kinds = [
        {
            "value": value,
            "label": Post.KIND_META[value][1],
            "icon": Post.KIND_META[value][0],
            "count": counts.get(value, 0),
        }
        for value in Post.Kind.values
    ]

    posts = published.closed(today) if show_closed else open_posts
    if kind:
        posts = posts.filter(kind=kind)
    if query:
        posts = _search(posts, query)
    filtered = bool(kind or query or show_closed)

    featured = None
    closing = []
    if not filtered:
        featured = open_posts.filter(pinned=True).first()
        closing = list(
            open_posts.filter(
                deadline__isnull=False,
                deadline__lte=today + timedelta(days=CLOSING_SOON_DAYS),
            )
            .exclude(pk=getattr(featured, "pk", None))
            .order_by("deadline")[:4]
        )
        posts = posts.exclude(pk=getattr(featured, "pk", None))
    if show_closed:
        posts = posts.order_by("-deadline")
    else:
        posts = posts.order_by("-pinned", "-published_at")

    page = Paginator(posts, PER_PAGE).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(
        request,
        "hub/index.html",
        {
            "kinds": kinds,
            "kind": kind,
            "kind_label": Post.KIND_META[kind][1] if kind else "",
            "query": query,
            "show_closed": show_closed,
            "filtered": filtered,
            "featured": featured,
            "closing": closing,
            "page": page,
            "open_count": sum(counts.values()),
            "closed_count": published.closed(today).count(),
            "params": params.urlencode(),
            **og_context(
                "Student Hub",
                "Internships, jobs, hackathons, scholarships and resources for CoCIS students.",
            ),
        },
    )


def detail(request: HttpRequest, slug: str) -> HttpResponse:
    post = get_object_or_404(Post.objects.select_related("posted_by"), slug=slug)
    is_live = post.status == Post.Status.PUBLISHED and post.published_at <= timezone.now()
    preview = not is_live and can_edit_post(request.user, post)
    if not is_live and not preview:
        raise Http404
    related = list(
        Post.objects.published()
        .open()
        .filter(kind=post.kind)
        .exclude(pk=post.pk)
        .order_by("-published_at")[:3]
    )
    return render(
        request,
        "hub/detail.html",
        {
            "post": post,
            "preview": preview,
            "related": related,
            "paragraphs": [p.strip() for p in post.body.split("\n\n") if p.strip()],
            "share": share_links(request.path, post.title),
            **og_context(
                post.title,
                post.summary,
                post.image.url if post.image else "",
                og_type="article",
            ),
        },
    )
