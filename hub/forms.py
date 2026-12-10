from __future__ import annotations

from django import forms

from .models import Post


class PostForm(forms.ModelForm):
    publish = forms.BooleanField(
        label="Publish now", required=False, initial=True, help_text="Untick to keep it a draft."
    )

    class Meta:
        model = Post
        fields = [
            "kind",
            "title",
            "organisation",
            "summary",
            "body",
            "link_url",
            "deadline",
            "location",
            "who_for",
            "image",
            "image_alt",
            "attachment",
            "attachment_name",
            "pinned",
        ]
        widgets = {
            "summary": forms.Textarea(attrs={"rows": 2}),
            "body": forms.Textarea(attrs={"rows": 8}),
            "deadline": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "image": forms.ClearableFileInput(attrs={"accept": "image/*"}),
            "attachment": forms.ClearableFileInput(attrs={"accept": "application/pdf,.pdf"}),
        }

    def clean_image(self):
        """Photos from phones carry where they were taken: re-save without EXIF/GPS."""
        from django.core.files.uploadedfile import UploadedFile

        from core.site_images import strip_metadata

        image = self.cleaned_data.get("image")
        if isinstance(image, UploadedFile):
            return strip_metadata(image)
        return image

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["publish"].initial = self.instance.status == Post.Status.PUBLISHED
