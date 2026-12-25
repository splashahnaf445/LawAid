"""
Serializers for appointments and availability slots (SYS-90, SYS-27).

All server-controlled fields (status, fee_amount, is_free, is_sos, ai_recommended,
scheduled_start, scheduled_end, hold_expires_at, client_id, cancelled_by,
cancel_reason, timestamps) are strictly read-only.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone
from rest_framework import serializers

from lawyers.models import PracticeArea
from .models import Appointment, AvailabilitySlot, ConsultationFormat

DHAKA_TZ = ZoneInfo('Asia/Dhaka')
DEFAULT_SLOT_FORMATS = ['video', 'audio', 'chat']
MAX_WEEKLY_SPAN_DAYS = 90


def _ensure_dhaka_aware(dt: datetime) -> datetime:
    """Interpret naive datetimes as Asia/Dhaka; keep aware datetimes as-is."""
    if timezone.is_naive(dt):
        return dt.replace(tzinfo=DHAKA_TZ)
    return dt


def _format_dhaka_iso(dt: datetime) -> str:
    """Serialize datetimes in Asia/Dhaka local ISO-8601 format (+06:00)."""
    return timezone.localtime(dt, DHAKA_TZ).isoformat()


class DhakaDateTimeField(serializers.DateTimeField):
    """DateTimeField that treats naive input as Asia/Dhaka and outputs Asia/Dhaka."""

    def to_internal_value(self, value):
        dt = super().to_internal_value(value)
        return _ensure_dhaka_aware(dt)

    def to_representation(self, value):
        if value is None:
            return None
        return _format_dhaka_iso(value)


class AvailabilitySlotSerializer(serializers.ModelSerializer):
    """Read-only serializer matching OpenAPI schema AvailabilitySlot."""
    lawyer_id = serializers.UUIDField(read_only=True)
    starts_at = DhakaDateTimeField(read_only=True)
    ends_at = DhakaDateTimeField(read_only=True)
    formats = serializers.SerializerMethodField()

    class Meta:
        model = AvailabilitySlot
        fields = [
            'id',
            'lawyer_id',
            'starts_at',
            'ends_at',
            'formats',
            'is_booked',
        ]
        read_only_fields = fields

    def get_formats(self, obj):
        return obj.get_formats_list()


class AvailabilitySlotCreateSerializer(serializers.Serializer):
    """Validate creation of a single lawyer availability slot (SYS-27)."""
    starts_at = DhakaDateTimeField()
    ends_at = DhakaDateTimeField()
    formats = serializers.ListField(
        child=serializers.ChoiceField(choices=ConsultationFormat.choices),
        required=False,
        allow_empty=False,
        default=list,
    )

    def validate_formats(self, value):
        if not value:
            return list(DEFAULT_SLOT_FORMATS)
        # Preserve order while deduplicating.
        seen = set()
        cleaned = []
        for item in value:
            if item not in seen:
                seen.add(item)
                cleaned.append(item)
        return cleaned

    def validate(self, attrs):
        starts_at = attrs['starts_at']
        ends_at = attrs['ends_at']
        if 'formats' not in attrs or not attrs['formats']:
            attrs['formats'] = list(DEFAULT_SLOT_FORMATS)

        now = timezone.now()
        if starts_at <= now:
            raise serializers.ValidationError({'starts_at': ['Slot start time must be in the future.']})
        if ends_at <= starts_at:
            raise serializers.ValidationError({'ends_at': ['End time must be after start time.']})
        return attrs


class WeeklySlotPatternSerializer(serializers.Serializer):
    """
    Validate a weekly recurring availability pattern (SYS-27).

    Example:
      {
        "weekdays": [0, 2],
        "start_time": "16:00",
        "end_time": "18:00",
        "slot_minutes": 30,
        "from_date": "2026-12-28",
        "to_date": "2027-01-10",
        "formats": ["video", "audio", "chat"]
      }
    Weekdays follow Python convention: 0=Monday .. 6=Sunday.
    Times are interpreted in Asia/Dhaka.
    """
    weekdays = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=6),
        allow_empty=False,
    )
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()
    slot_minutes = serializers.IntegerField(min_value=10, max_value=240)
    from_date = serializers.DateField()
    to_date = serializers.DateField()
    formats = serializers.ListField(
        child=serializers.ChoiceField(choices=ConsultationFormat.choices),
        required=False,
        allow_empty=False,
        default=list,
    )

    def validate_weekdays(self, value):
        return sorted(set(value))

    def validate_formats(self, value):
        if not value:
            return list(DEFAULT_SLOT_FORMATS)
        seen = set()
        cleaned = []
        for item in value:
            if item not in seen:
                seen.add(item)
                cleaned.append(item)
        return cleaned

    def validate(self, attrs):
        if 'formats' not in attrs or not attrs['formats']:
            attrs['formats'] = list(DEFAULT_SLOT_FORMATS)

        start_time = attrs['start_time']
        end_time = attrs['end_time']
        from_date = attrs['from_date']
        to_date = attrs['to_date']
        slot_minutes = attrs['slot_minutes']
        weekdays = set(attrs['weekdays'])

        if end_time <= start_time:
            raise serializers.ValidationError({'end_time': ['End time must be after start time.']})
        if to_date < from_date:
            raise serializers.ValidationError({'to_date': ['End date must not be earlier than start date.']})
        if (to_date - from_date).days > MAX_WEEKLY_SPAN_DAYS:
            raise serializers.ValidationError(
                {'to_date': [f'Date range cannot exceed {MAX_WEEKLY_SPAN_DAYS} days.']}
            )

        now = timezone.now()
        step = timedelta(minutes=slot_minutes)
        windows = []

        day = from_date
        while day <= to_date:
            if day.weekday() in weekdays:
                cursor = datetime.combine(day, start_time, tzinfo=DHAKA_TZ)
                day_end = datetime.combine(day, end_time, tzinfo=DHAKA_TZ)
                while cursor + step <= day_end:
                    slot_end = cursor + step
                    if cursor <= now:
                        raise serializers.ValidationError(
                            {'from_date': ['Generated slots must all start in the future.']}
                        )
                    windows.append((cursor, slot_end))
                    cursor = slot_end
            day += timedelta(days=1)

        if not windows:
            raise serializers.ValidationError(
                {'non_field_errors': ['No slots match the given weekdays, times, and date range.']}
            )

        attrs['_slot_windows'] = windows
        return attrs


class AppointmentSerializer(serializers.ModelSerializer):
    """
    Read-only serializer matching OpenAPI schema Appointment and db/schema.sql.

    Every server-set field is read_only so clients cannot tamper with status,
    fee_amount, ownership, or timestamps.
    """
    client_id = serializers.UUIDField(read_only=True)
    lawyer_id = serializers.UUIDField(read_only=True)
    slot_id = serializers.UUIDField(read_only=True, allow_null=True)
    proposed_slot_id = serializers.UUIDField(read_only=True, allow_null=True)
    practice_area_id = serializers.IntegerField(read_only=True, allow_null=True)
    cancelled_by = serializers.UUIDField(source='cancelled_by_id', read_only=True, allow_null=True)

    class Meta:
        model = Appointment
        fields = [
            'id',
            'client_id',
            'lawyer_id',
            'slot_id',
            'proposed_slot_id',
            'case_id',
            'practice_area_id',
            'format',
            'status',
            'scheduled_start',
            'scheduled_end',
            'issue_summary',
            'fee_amount',
            'is_free',
            'is_sos',
            'ai_recommended',
            'hold_expires_at',
            'cancelled_by',
            'cancel_reason',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields


class AppointmentCreateSerializer(serializers.Serializer):
    """
    Explicit write allowlist for creating an appointment (booking a slot).

    Any server-controlled fields supplied in the request body (such as status,
    fee_amount, fee, client_id, is_sos, scheduled_start, etc.) are ignored.
    """
    lawyer_id = serializers.UUIDField()
    slot_id = serializers.UUIDField()
    format = serializers.ChoiceField(choices=ConsultationFormat.choices)
    issue_summary = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    practice_area_id = serializers.IntegerField(required=False, allow_null=True)
    case_id = serializers.UUIDField(required=False, allow_null=True)

    # Read-only declarations ensure server-set fields are never accepted as writable
    # even if inspected via serializer.fields.
    status = serializers.CharField(read_only=True)
    fee_amount = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    is_free = serializers.BooleanField(read_only=True)
    is_sos = serializers.BooleanField(read_only=True)
    ai_recommended = serializers.BooleanField(read_only=True)
    hold_expires_at = serializers.DateTimeField(read_only=True)

    def validate_practice_area_id(self, value):
        if value is not None and not PracticeArea.objects.filter(id=value).exists():
            raise serializers.ValidationError("Practice area does not exist.")
        return value


class LawyerAppointmentSerializer(AppointmentSerializer):
    """Extends AppointmentSerializer with read-only client name for the lawyer portal."""
    client_name = serializers.CharField(source='client.user.full_name', read_only=True)

    class Meta(AppointmentSerializer.Meta):
        fields = AppointmentSerializer.Meta.fields + ['client_name']
        read_only_fields = fields


class AppointmentDeclineSerializer(serializers.Serializer):
    """Matches OpenAPI schema AppointmentReason."""
    reason = serializers.CharField(required=True, min_length=5)


class AppointmentRescheduleSerializer(serializers.Serializer):
    """Matches OpenAPI schema AppointmentReschedule."""
    proposed_slot_id = serializers.UUIDField(required=True)
