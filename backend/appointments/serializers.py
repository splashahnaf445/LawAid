"""
Serializers for appointments and availability slots (SYS-90).

All server-controlled fields (status, fee_amount, is_free, is_sos, ai_recommended,
scheduled_start, scheduled_end, hold_expires_at, client_id, cancelled_by,
cancel_reason, timestamps) are strictly read-only.
"""
from rest_framework import serializers

from lawyers.models import PracticeArea
from .models import Appointment, AvailabilitySlot, ConsultationFormat


class AvailabilitySlotSerializer(serializers.ModelSerializer):
    """Read-only serializer matching OpenAPI schema AvailabilitySlot."""
    lawyer_id = serializers.UUIDField(read_only=True)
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
