from __future__ import annotations

from django import forms

from .models import GalleryImage


class GalleryImageForm(forms.ModelForm):
    """Alt text is required on every upload (NFR-03); images only, under 5 MB (NFR-05)."""

    class Meta:
        model = GalleryImage
        fields = ["image", "alt_text", "caption", "credit", "credit_url", "order"]
        widgets = {"image": forms.ClearableFileInput(attrs={"accept": "image/*"})}
