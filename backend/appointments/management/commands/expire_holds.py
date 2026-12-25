from django.core.management.base import BaseCommand

from appointments.services import release_expired_holds


class Command(BaseCommand):
    help = 'Expire overdue unpaid appointment holds and free their slots (calls expire_unpaid_holds()).'

    def handle(self, *args, **options):
        count = release_expired_holds()
        self.stdout.write(
            self.style.SUCCESS(f'Expired {count} unpaid appointment hold(s).')
        )
