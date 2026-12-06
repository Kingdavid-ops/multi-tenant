from django.core.management.base import BaseCommand
from apps.permissions.services import ensure_default_permissions


class Command(BaseCommand):
    help = "Seed canonical system permissions."

    def handle(self, *args, **options):
        perms = ensure_default_permissions()
        self.stdout.write(self.style.SUCCESS(f"Seeded {len(perms)} permissions."))
