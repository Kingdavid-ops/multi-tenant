import uuid
from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    email = models.EmailField(unique=True)

    phone_number = models.CharField(
        max_length=20,
        blank=True
    )


class EmployeeDevice(models.Model):
    class DeviceType(models.TextChoices):
        MOBILE = "mobile", "Mobile"
        COMPUTER = "computer", "Computer"
        TABLET = "tablet", "Tablet"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="devices")
    device_name = models.CharField(max_length=150)
    device_identifier = models.CharField(max_length=150)
    device_type = models.CharField(max_length=20, choices=DeviceType.choices, default=DeviceType.MOBILE)
    is_active = models.BooleanField(default=True)
    last_login_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "device_identifier"], name="unique_user_device")
        ]