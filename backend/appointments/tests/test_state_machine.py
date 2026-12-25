"""
Table-driven tests for the appointment state machine (SYS-30, SRS 7.7).

Runs against the real PostgreSQL schema (`appointment_status` enum,
`trg_appt_status_log` trigger writing `appointment_status_history`, and
`trg_appt_slot_sync` trigger freeing slots on `expire_holds`).
"""
from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from accounts.models import AccountStatus, ClientProfile, User, UserRole
from appointments.models import (
    Appointment,
    AppointmentStatus,
    AppointmentStatusHistory,
    AvailabilitySlot,
    ConsultationFormat,
)
from appointments.state_machine import (
    InvalidTransitionError,
    SYSTEM_ACTOR,
    TRANSITIONS,
    TransitionPermissionError,
    transition,
)
from lawyers.models import LawyerProfile, VerificationStatus

PASSWORD = 'LawAid@123'


class AppointmentStateMachineTests(TestCase):
    def setUp(self):
        self.now = timezone.now()

        self.client_user = User.objects.create_user(
            email='sys30.client@example.com',
            full_name='Client One',
            password=PASSWORD,
            role=UserRole.CLIENT,
            status=AccountStatus.ACTIVE,
        )
        self.client_profile = ClientProfile.objects.create(user=self.client_user)

        self.other_client_user = User.objects.create_user(
            email='sys30.client2@example.com',
            full_name='Client Two',
            password=PASSWORD,
            role=UserRole.CLIENT,
            status=AccountStatus.ACTIVE,
        )
        self.other_client_profile = ClientProfile.objects.create(user=self.other_client_user)

        self.lawyer_user = User.objects.create_user(
            email='sys30.lawyer@example.com',
            full_name='Adv. One',
            password=PASSWORD,
            role=UserRole.LAWYER,
            status=AccountStatus.ACTIVE,
        )
        self.lawyer_profile = LawyerProfile.objects.create(
            user=self.lawyer_user,
            bar_council_no='SYS30-101',
            consultation_fee=Decimal('1500.00'),
            formats='video,audio',
            verification_status=VerificationStatus.APPROVED,
            verified_at=self.now,
        )

        self.admin_user = User.objects.create_user(
            email='sys30.admin@example.com',
            full_name='Admin One',
            password=PASSWORD,
            role=UserRole.ADMIN,
            status=AccountStatus.ACTIVE,
        )

        self.actors = {
            'client': self.client_user,
            'lawyer': self.lawyer_user,
            'admin': self.admin_user,
            'system': SYSTEM_ACTOR,
        }

    def _make_appointment(self, status, slot=None, hold_expires_at=None):
        return Appointment.objects.create(
            client=self.client_profile,
            lawyer=self.lawyer_profile,
            slot=slot,
            format=ConsultationFormat.VIDEO,
            status=status,
            scheduled_start=self.now + timedelta(days=2),
            scheduled_end=self.now + timedelta(days=2, minutes=30),
            fee_amount=Decimal('1500.00'),
            hold_expires_at=hold_expires_at,
        )

    def test_enum_matches_transition_table_keys(self):
        self.assertEqual(set(AppointmentStatus.values), set(TRANSITIONS.keys()))

    def test_every_legal_transition_succeeds_and_logs_history_with_actor(self):
        for from_status, targets in TRANSITIONS.items():
            for to_status, roles in targets.items():
                for role in sorted(roles):
                    with self.subTest(from_status=from_status, to_status=to_status, role=role):
                        appt = self._make_appointment(from_status)
                        actor = self.actors[role]
                        updated = transition(appt, to_status, actor, note=f'{from_status}->{to_status}')
                        self.assertEqual(updated.status, to_status)

                        history = (
                            AppointmentStatusHistory.objects.filter(
                                appointment_id=appt.id,
                                from_status=from_status,
                                to_status=to_status,
                            )
                            .order_by('-id')
                            .first()
                        )
                        self.assertIsNotNone(history)
                        expected_actor_id = None if role == SYSTEM_ACTOR else actor.id
                        self.assertEqual(history.changed_by_id, expected_actor_id)
                        self.assertEqual(history.note, f'{from_status}->{to_status}')

    def test_illegal_transitions_raise_409_error(self):
        illegal_cases = [
            (AppointmentStatus.SLOT_RESERVED, AppointmentStatus.CONFIRMED),
            (AppointmentStatus.SLOT_RESERVED, AppointmentStatus.COMPLETED),
            (AppointmentStatus.PAYMENT_PENDING, AppointmentStatus.CONFIRMED),
            (AppointmentStatus.AWAITING_LAWYER, AppointmentStatus.COMPLETED),
            (AppointmentStatus.CONFIRMED, AppointmentStatus.AWAITING_LAWYER),
            (AppointmentStatus.IN_PROGRESS, AppointmentStatus.CANCELLED),
            (AppointmentStatus.COMPLETED, AppointmentStatus.CONFIRMED),
            (AppointmentStatus.EXPIRED, AppointmentStatus.CONFIRMED),
            (AppointmentStatus.REFUNDED, AppointmentStatus.AWAITING_LAWYER),
            (AppointmentStatus.CLOSED, AppointmentStatus.DISPUTED),
            (AppointmentStatus.DECLINED, AppointmentStatus.CONFIRMED),
            (AppointmentStatus.CANCELLED, AppointmentStatus.CONFIRMED),
        ]
        for from_status, to_status in illegal_cases:
            with self.subTest(from_status=from_status, to_status=to_status):
                appt = self._make_appointment(from_status)
                with self.assertRaises(InvalidTransitionError) as ctx:
                    transition(appt, to_status, self.admin_user)
                self.assertEqual(ctx.exception.status_code, 409)

    def test_wrong_role_and_non_owner_raise_403_error(self):
        wrong_role_cases = [
            (AppointmentStatus.AWAITING_LAWYER, AppointmentStatus.CONFIRMED, self.client_user),
            (AppointmentStatus.AWAITING_LAWYER, AppointmentStatus.DECLINED, self.client_user),
            (AppointmentStatus.AWAITING_LAWYER, AppointmentStatus.RESCHEDULED, self.admin_user),
            (AppointmentStatus.RESCHEDULED, AppointmentStatus.CONFIRMED, self.lawyer_user),
            (AppointmentStatus.COMPLETED, AppointmentStatus.PAYMENT_RELEASED, self.lawyer_user),
            (AppointmentStatus.DISPUTED, AppointmentStatus.REFUNDED, self.client_user),
            (AppointmentStatus.DISPUTED, AppointmentStatus.REFUNDED, self.lawyer_user),
            # Non-owner client trying a client transition
            (AppointmentStatus.RESCHEDULED, AppointmentStatus.CONFIRMED, self.other_client_user),
        ]
        for from_status, to_status, actor in wrong_role_cases:
            with self.subTest(from_status=from_status, to_status=to_status, actor=actor.email):
                appt = self._make_appointment(from_status)
                with self.assertRaises(TransitionPermissionError) as ctx:
                    transition(appt, to_status, actor)
                self.assertEqual(ctx.exception.status_code, 403)

    def test_expired_hold_frees_slot_via_expire_holds(self):
        slot = AvailabilitySlot.objects.create(
            lawyer=self.lawyer_profile,
            starts_at=self.now + timedelta(days=3),
            ends_at=self.now + timedelta(days=3, minutes=30),
            formats='video',
            is_booked=False,
        )
        appt = self._make_appointment(
            AppointmentStatus.SLOT_RESERVED,
            slot=slot,
            hold_expires_at=self.now - timedelta(minutes=2),
        )
        slot.refresh_from_db()
        self.assertTrue(slot.is_booked)

        out = StringIO()
        call_command('expire_holds', stdout=out)

        appt.refresh_from_db()
        slot.refresh_from_db()
        self.assertEqual(appt.status, AppointmentStatus.EXPIRED)
        self.assertFalse(slot.is_booked)
