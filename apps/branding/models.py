import uuid
from django.conf import settings
from django.db import models


class CompanyBranding(models.Model):
    """Per-company workspace branding, colors, and receipt header/footer."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.OneToOneField(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="branding",
    )
    logo_url = models.URLField(blank=True)
    cover_image_url = models.URLField(blank=True)
    primary_color = models.CharField(max_length=20, default="#1D4ED8")
    secondary_color = models.CharField(max_length=20, default="#1E293B")
    accent_color = models.CharField(max_length=20, default="#06B6D4")
    background_color = models.CharField(max_length=20, default="#FFFFFF")
    text_color = models.CharField(max_length=20, default="#0F172A")
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=30, blank=True)
    receipt_header = models.CharField(max_length=255, blank=True)
    receipt_footer = models.CharField(
        max_length=255,
        default="Thank you for your patronage!",
    )
    allow_branch_overrides = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Branding: {self.company.name}"


class UserAppearancePreference(models.Model):
    """Per-user light/dark/system mode preference."""

    class ThemeMode(models.TextChoices):
        LIGHT = "light", "Light"
        DARK = "dark", "Dark"
        SYSTEM = "system", "System Default"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="appearance_preference",
    )
    theme_mode = models.CharField(
        max_length=10,
        choices=ThemeMode.choices,
        default=ThemeMode.SYSTEM,
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user} - {self.theme_mode}"
