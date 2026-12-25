from django.core.management.base import BaseCommand

from notifications.services import dispatch_due


class Command(BaseCommand):
    help = "Send due notifications. Schedule every minute (cron / Task Scheduler)."

    def handle(self, *args, **options):
        sent, failed = dispatch_due()
        self.stdout.write(f"sent={sent} failed={failed}")
