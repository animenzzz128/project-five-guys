"""Delete AIUsage rows older than --days (default 30); only today's rows matter for the limit (#49)."""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from ai.models import AIUsage


class Command(BaseCommand):
    help = "Delete AI usage records older than N days (default 30)."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=30)

    def handle(self, *args, days, **options):
        days = max(days, 1)
        deleted, _ = AIUsage.objects.filter(created_at__lt=timezone.now() - timedelta(days=days)).delete()
        self.stdout.write(f"Deleted {deleted} AI usage records older than {days} days.")
