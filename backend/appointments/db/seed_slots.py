"""
Idempotent seed helper for availability slots and sample client appointments.
Safe to call repeatedly via `python manage.py seed`.
"""
from datetime import timedelta
from django.utils import timezone

from accounts.models import ClientProfile, User, UserRole
from lawyers.models import LawyerProfile, VerificationStatus
from .models import (
    Appointment,
    AppointmentStatus,
    AppointmentStatusHistory,
    ConsultationFormat,
    LawyerAvailabilitySlot,
)


def seed_appointments_and_slots():
    """Creates upcoming slots for approved lawyers and sample appointments for demo clients."""
    now = timezone.now().replace(minute=0, second=0, microsecond=0)

    # Ensure every seeded client has a ClientProfile row (required by FK appointments.client_id).
    clients = list(User.objects.filter(role=UserRole.CLIENT))
    for client_user in clients:
        ClientProfile.objects.get_or_create(user=client_user)

    approved_lawyers = list(
        LawyerProfile.objects.filter(verification_status=VerificationStatus.APPROVED).select_related('user')
    )
    if not approved_lawyers:
        return {'slots_created': 0, 'appointments_created': 0}

    slots_created = 0
    for lawyer in approved_lawyers:
        if lawyer.availability_slots.exists():
            continue
        duration = timedelta(minutes=lawyer.session_minutes or 30)
        formats_str = 'video,audio,chat,in_person'
        for day in range(1, 8):
            for hour in (10, 15):
                starts_at = now + timedelta(days=day, hours=hour - now.hour)
                if starts_at <= timezone.now():
                    continue
                LawyerAvailabilitySlot.objects.get_or_create(
                    lawyer=lawyer,
                    starts_at=starts_at,
                    defaults={
                        'ends_at': starts_at + duration,
                        'formats': formats_str,
                        'is_booked': False,
                    },
                )
                slots_created += 1

    appointments_created = 0
    primary_client_user = clients[0] if clients else None
    if primary_client_user:
        client_profile, _ = ClientProfile.objects.get_or_create(user=primary_client_user)
        if not Appointment.objects.filter(client=client_profile).exists():
            first_lawyer = approved_lawyers[0]
            second_lawyer = approved_lawyers[1] if len(approved_lawyers) > 1 else first_lawyer

            # 1. Upcoming confirmed appointment tied to an open slot
            first_slot = first_lawyer.availability_slots.filter(
                is_booked=False,
                starts_at__gt=timezone.now(),
            ).order_by('starts_at').first()
            if first_slot:
                appt = Appointment.objects.create(
                    client=client_profile,
                    lawyer=first_lawyer,
                    slot=first_slot,
                    format=ConsultationFormat.VIDEO,
                    status=AppointmentStatus.CONFIRMED,
                    scheduled_start=first_slot.starts_at,
                    scheduled_end=first_slot.ends_at,
                    issue_summary='Property boundary dispute notice received; need injunction review.',
                    fee_amount=first_lawyer.consultation_fee,
                )
                first_slot.is_booked = True
                first_slot.save(update_fields=['is_booked'])
                AppointmentStatusHistory.objects.create(
                    appointment=appt,
                    from_status=None,
                    to_status=AppointmentStatus.CONFIRMED,
                    changed_by=first_lawyer.user,
                    note='Seeded confirmed consultation.',
                )
                appointments_created += 1

            # 2. Upcoming pending (awaiting_lawyer) appointment
            second_slot = second_lawyer.availability_slots.filter(
                is_booked=False,
                starts_at__gt=timezone.now(),
            ).order_by('starts_at').first()
            if second_slot:
                appt2 = Appointment.objects.create(
                    client=client_profile,
                    lawyer=second_lawyer,
                    slot=second_slot,
                    format=ConsultationFormat.IN_PERSON,
                    status=AppointmentStatus.AWAITING_LAWYER,
                    scheduled_start=second_slot.starts_at,
                    scheduled_end=second_slot.ends_at,
                    issue_summary='Initial family custody advice and required court filings.',
                    fee_amount=second_lawyer.consultation_fee,
                )
                second_slot.is_booked = True
                second_slot.save(update_fields=['is_booked'])
                AppointmentStatusHistory.objects.create(
                    appointment=appt2,
                    from_status=None,
                    to_status=AppointmentStatus.AWAITING_LAWYER,
                    changed_by=primary_client_user,
                    note='Seeded pending consultation request.',
                )
                appointments_created += 1

            # 3. Past completed appointment
            past_start = timezone.now() - timedelta(days=5)
            Appointment.objects.create(
                client=client_profile,
                lawyer=first_lawyer,
                slot=None,
                format=ConsultationFormat.AUDIO,
                status=AppointmentStatus.COMPLETED,
                scheduled_start=past_start,
                scheduled_end=past_start + timedelta(minutes=30),
                issue_summary='Reviewed lease agreement clauses and renewal notice.',
                fee_amount=first_lawyer.consultation_fee,
            )
            appointments_created += 1

    return {'slots_created': slots_created, 'appointments_created': appointments_created}
