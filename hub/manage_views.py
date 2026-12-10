"""Student Hub posting (/manage/hub/): Organisers and the Super-admin. Every change is
audited."""

from __future__ import annotations

from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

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


@require(can_post)
def post_list(request: HttpRequest) -> HttpResponse:
    posts = Post.objects.select_related("posted_by")
    if not is_super_admin(request.user):
        posts = posts.filter(posted_by=request.user)
    today = timezone.localdate()
    return render(
        request,
        "hub/manage/list.html",
        {
            "posts": posts.order_by("-created_at"),
            "today": today,
            "all_posts": is_super_admin(request.user),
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
