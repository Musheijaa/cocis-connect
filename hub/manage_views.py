"""Student Hub posting (/manage/hub/): Organisers and the Super-admin. Every change is
audited."""

from __future__ import annotations

from urllib.parse import urlencode

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F, Q, QuerySet
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.roles import is_super_admin
from core.audit import audit
from core.permissions import require

from .forms import PostForm
from .models import Post
from .permissions import can_post, post_check

AUDITED = ["kind", "title", "organisation", "summary", "link_url", "deadline", "location",
           "who_for", "pinned", "status"]  # fmt: skip


def _snapshot(post: Post) -> dict[str, str]:
    return {f: str(getattr(post, f) or "") for f in AUDITED}


def _editable(user) -> QuerySet[Post]:  # type: ignore[no-untyped-def]
    """Posts this person may change: their own, or every post for the Super-admin."""
    posts = Post.objects.select_related("posted_by")
    return posts if is_super_admin(user) else posts.filter(posted_by=user)


STATES = {
    "live": ("Live", lambda qs, today: qs.published().open(today)),
    "draft": ("Drafts", lambda qs, today: qs.filter(status=Post.Status.DRAFT)),
    "closed": ("Closed", lambda qs, today: qs.filter(status=Post.Status.PUBLISHED).closed(today)),
    "featured": ("Featured", lambda qs, today: qs.filter(pinned=True)),
}
SORTS = {
    "new": ("Newest first", ("-created_at",)),
    "updated": ("Recently changed", ("-updated_at",)),
    "deadline": ("Deadline soonest", (F("deadline").asc(nulls_last=True), "-created_at")),
    "title": ("Title A–Z", ("title",)),
}


@require(can_post)
def post_list(request: HttpRequest) -> HttpResponse:
    today = timezone.localdate()
    mine = _editable(request.user)
    q = request.GET.get("q", "").strip()
    kind = request.GET.get("kind", "")
    state = request.GET.get("state", "")
    sort = request.GET.get("sort", "new")
    posts = mine
    if q:
        posts = posts.filter(
            Q(title__icontains=q) | Q(organisation__icontains=q) | Q(summary__icontains=q)
            | Q(location__icontains=q)
        )  # fmt: skip
    if kind in Post.Kind.values:
        posts = posts.filter(kind=kind)
    if state in STATES:
        posts = STATES[state][1](posts, today)
    posts = posts.order_by(*SORTS.get(sort, SORTS["new"])[1])
    page = Paginator(posts, 25).get_page(request.GET.get("page"))
    params = {k: v for k, v in {"q": q, "kind": kind, "state": state, "sort": sort}.items() if v}
    return render(
        request,
        "hub/manage/list.html",
        {
            "page": page,
            "q": q,
            "kind": kind,
            "state": state,
            "sort": sort,
            "qs": urlencode(params),
            "kinds": Post.Kind.choices,
            "sorts": [(k, label) for k, (label, _) in SORTS.items()],
            "states": [
                (key, label, fn(mine, today).count()) for key, (label, fn) in STATES.items()
            ],
            "total": mine.count(),
            "all_posts": is_super_admin(request.user),
            "today": today,
        },
    )


def _save(request: HttpRequest, form: PostForm, post: Post | None) -> Post:
    before = _snapshot(post) if post else {}
    obj = form.save(commit=False)
    if post is None:
        obj.posted_by = request.user
    obj.status = Post.Status.PUBLISHED if form.cleaned_data["publish"] else Post.Status.DRAFT
    obj.save()
    after = _snapshot(obj)
    changes = {k: [before.get(k, ""), v] for k, v in after.items() if before.get(k, "") != v}
    audit(request.user, "hub.post_created" if post is None else "hub.post_changed", obj,
          changes=changes)  # fmt: skip
    return obj


@require(can_post)
def create(request: HttpRequest) -> HttpResponse:
    form = PostForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        post = _save(request, form, None)
        messages.success(
            request,
            (
                "Posted to the Student Hub."
                if post.status == Post.Status.PUBLISHED
                else "Draft saved."
            ),
        )
        if request.POST.get("then") == "another":
            return redirect("hub_manage:create")
        return redirect("hub_manage:list")
    return render(request, "hub/manage/form.html", {"form": form, "post": None})


@require(post_check)
def edit(request: HttpRequest, pk: int) -> HttpResponse:
    post = get_object_or_404(Post, pk=pk)
    form = PostForm(request.POST or None, request.FILES or None, instance=post)
    if request.method == "POST" and form.is_valid():
        _save(request, form, Post.objects.get(pk=pk))
        messages.success(request, "Changes saved.")
        return redirect("hub_manage:list")
    return render(request, "hub/manage/form.html", {"form": form, "post": post})


@require(post_check)
def delete(request: HttpRequest, pk: int) -> HttpResponse:
    post = get_object_or_404(Post, pk=pk)
    if request.method == "POST":
        audit(request.user, "hub.post_deleted", post, changes=_snapshot(post))
        post.delete()
        messages.success(request, f"“{post.title}” removed from the Student Hub.")
        return redirect("hub_manage:list")
    return render(request, "hub/manage/delete.html", {"post": post})


# --- Quick actions (one post) and bulk actions -----------------------------------------------


def _back(request: HttpRequest) -> HttpResponse:
    """Return to the list with its filters, or wherever the form said."""
    nxt = request.POST.get("next", "")
    if nxt and url_has_allowed_host_and_scheme(nxt, {request.get_host()}):
        return redirect(nxt)
    return redirect("hub_manage:list")


def _set(request: HttpRequest, post: Post, **fields: object) -> None:
    before = _snapshot(post)
    for name, value in fields.items():
        setattr(post, name, value)
    post.save()
    after = _snapshot(post)
    audit(request.user, "hub.post_changed", post,
          changes={k: [before[k], v] for k, v in after.items() if before[k] != v})  # fmt: skip


@require_POST
@require(post_check)
def toggle_publish(request: HttpRequest, pk: int) -> HttpResponse:
    post = get_object_or_404(Post, pk=pk)
    if post.status == Post.Status.PUBLISHED:
        _set(request, post, status=Post.Status.DRAFT)
        messages.success(request, f"“{post.title}” is now a draft and hidden from the Hub.")
    else:
        _set(request, post, status=Post.Status.PUBLISHED)
        messages.success(request, f"“{post.title}” is live on the Student Hub.")
    return _back(request)


@require_POST
@require(post_check)
def toggle_feature(request: HttpRequest, pk: int) -> HttpResponse:
    post = get_object_or_404(Post, pk=pk)
    _set(request, post, pinned=not post.pinned)
    messages.success(
        request,
        (
            f"“{post.title}” is featured at the top of the Hub."
            if post.pinned
            else f"“{post.title}” is no longer featured."
        ),
    )
    return _back(request)


@require_POST
@require(post_check)
def duplicate(request: HttpRequest, pk: int) -> HttpResponse:
    """A draft copy to edit, e.g. for next year's edition of the same programme."""
    original = get_object_or_404(Post, pk=pk)
    copy = Post.objects.create(
        kind=original.kind,
        title=f"Copy of {original.title}"[:200],
        organisation=original.organisation,
        summary=original.summary,
        body=original.body,
        link_url=original.link_url,
        deadline=None,
        location=original.location,
        who_for=original.who_for,
        image=original.image,
        image_alt=original.image_alt,
        attachment=original.attachment,
        attachment_name=original.attachment_name,
        status=Post.Status.DRAFT,
        posted_by=request.user,
    )
    audit(request.user, "hub.post_created", copy, changes={"copied_from": original.pk})
    messages.success(request, "Copy saved as a draft. Set the new deadline and publish it.")
    return redirect("hub_manage:edit", copy.pk)


BULK = {
    "publish": "Publish",
    "draft": "Move to drafts",
    "feature": "Feature",
    "unfeature": "Stop featuring",
    "delete": "Remove",
}


@require_POST
@require(can_post)
def bulk(request: HttpRequest) -> HttpResponse:
    action = request.POST.get("action", "")
    ids = [int(i) for i in request.POST.getlist("ids") if i.isdigit()]
    posts = list(_editable(request.user).filter(pk__in=ids))  # never someone else's post
    if action not in BULK or not posts:
        messages.error(request, "Tick at least one post and choose what to do.")
        return _back(request)
    if action == "delete":
        if request.POST.get("confirm") != "yes":
            return render(
                request,
                "hub/manage/bulk_delete.html",
                {"posts": posts, "next": request.POST.get("next", "")},
            )
        with transaction.atomic():
            for post in posts:
                audit(request.user, "hub.post_deleted", post, changes=_snapshot(post))
                post.delete()
        messages.success(request, f"{len(posts)} post{'s' if len(posts) != 1 else ''} removed.")
        return _back(request)
    fields = {
        "publish": {"status": Post.Status.PUBLISHED},
        "draft": {"status": Post.Status.DRAFT},
        "feature": {"pinned": True},
        "unfeature": {"pinned": False},
    }[action]
    with transaction.atomic():
        for post in posts:
            _set(request, post, **fields)
    messages.success(
        request, f"{BULK[action]}: {len(posts)} post{'s' if len(posts) != 1 else ''} updated."
    )
    return _back(request)
