"""
DRF serializers strictly aligned with docs/api/openapi.yaml
(`AvailabilitySlot`, `Appointment`, `AppointmentCreate`, `AppointmentReason`,
`AppointmentStatusHistory`).
"""
from rest_framework import serializers

from appointments.db.models import (
    Appointment,
    AppointmentStatusHistory,
    ConsultationFormat,
    LawyerAvailabilitySlot,
)
from appointments.services.state_machine import (
    can_cancel_appointment,
    get_format_label,
    get_format_mode,
    get_ui_status_badge,
)


class AvailabilitySlotSerializer(serializers.ModelSerializer):
    lawyer_id = serializers.UUIDField(source='lawyer.user_id', read_only=True)
    formats = serializers.SerializerMethodField()

    class Meta:
        model = LawyerAvailabilitySlot
        fields = [
            'id',
            'lawyer_id',
            'starts_at',
            'ends_at',
            'formats',
            'is_booked',
        ]

    def get_formats(self, obj) -> list[str]:
        return obj.format_list


class AppointmentSerializer(serializers.ModelSerializer):
    # Canonical OpenAPI fields
    client_id = serializers.UUIDField(source='client.user_id', read_only=True)
    lawyer_id = serializers.UUIDField(source='lawyer.user_id', read_only=True)
    slot_id = serializers.UUIDField(source='slot.id', read_only=True, allow_null=True)
    proposed_slot_id = serializers.UUIDField(
        source='proposed_slot.id', read_only=True, allow_null=True
    )
    practice_area_id = serializers.IntegerField(
        source='practice_area.id', read_only=True, allow_null=True
    )
    cancelled_by = serializers.UUIDField(
        source='cancelled_by_id', read_only=True, allow_null=True
    )
    is_free = serializers.BooleanField(read_only=True)

    # Helpful read-only UI metadata (non-breaking additions)
    ui_status = serializers.SerializerMethodField()
    format_mode = serializers.SerializerMethodField()
    format_label = serializers.SerializerMethodField()
    can_cancel = serializers.SerializerMethodField()
    lawyer_name = serializers.CharField(source='lawyer.user.full_name', read_only=True)
    lawyer_honorific = serializers.CharField(source='lawyer.honorific', read_only=True)
    lawyer_headline = serializers.CharField(source='lawyer.headline', read_only=True)
    lawyer_bar_council_no = serializers.CharField(source='lawyer.bar_council_no', read_only=True)
    lawyer_district = serializers.CharField(source='lawyer.district', read_only=True)
    lawyer_avatar_url = serializers.CharField(
        source='lawyer.user.avatar_url', read_only=True, allow_null=True
    )
    lawyer_chamber_address = serializers.CharField(source='lawyer.chamber_address', read_only=True)
    client_name = serializers.CharField(source='client.user.full_name', read_only=True)
    practice_area_name = serializers.CharField(
        source='practice_area.name_en', read_only=True, allow_null=True
    )

    class Meta:
        model = Appointment
        fields = [
            # Canonical OpenAPI fields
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
            # UI display metadata
            'ui_status',
            'format_mode',
            'format_label',
            'can_cancel',
            'lawyer_name',
            'lawyer_honorific',
            'lawyer_headline',
            'lawyer_bar_council_no',
            'lawyer_district',
            'lawyer_avatar_url',
            'lawyer_chamber_address',
            'client_name',
            'practice_area_name',
        ]
        read_only_fields = fields

    def get_ui_status(self, obj) -> str:
        return get_ui_status_badge(obj.status)

    def get_format_mode(self, obj) -> str:
        return get_format_mode(obj.format)

    def get_format_label(self, obj) -> str:
        return get_format_label(obj.format)

    def get_can_cancel(self, obj) -> bool:
        return can_cancel_appointment(obj)


class AppointmentCreateSerializer(serializers.Serializer):
    """Matches OpenAPI `AppointmentCreate`."""
    lawyer_id = serializers.UUIDField(required=True)
    slot_id = serializers.UUIDField(required=True)
    format = serializers.ChoiceField(choices=ConsultationFormat.choices, required=True)
    issue_summary = serializers.CharField(required=False, allow_blank=True, max_length=1000, default='')
    practice_area_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    case_id = serializers.UUIDField(required=False, allow_null=True, default=None)


class AppointmentReasonSerializer(serializers.Serializer):
    """Matches OpenAPI `AppointmentReason`."""
    reason = serializers.CharField(required=True, min_length=5, max_length=1000)


class AppointmentStatusHistorySerializer(serializers.ModelSerializer):
    appointment_id = serializers.UUIDField(source='appointment.id', read_only=True)
    changed_by = serializers.UUIDField(
        source='changed_by_id', read_only=True, allow_null=True
    )
    changed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = AppointmentStatusHistory
        fields = [
            'id',
            'appointment_id',
            'from_status',
            'to_status',
            'changed_by',
            'changed_by_name',
            'note',
            'changed_at',
        ]
        read_only_fields = fields

    def get_changed_by_name(self, obj):
        return obj.changed_by.full_name if obj.changed_by_id and obj.changed_by else None
