"""
Serializers for the cases app (SYS-91).

All read serializers match docs/api/openapi.yaml and expose only safe metadata
(case_documents.file_url is intentionally never returned).
Server-controlled fields (author_id, uploaded_by, verified_by, verified_at,
lawyer_id, next_hearing_at, timestamps) are strictly read-only.
"""
from django.conf import settings
from django.utils import timezone
from rest_framework import serializers

from accounts.models import ClientProfile
from lawyers.models import Court, PracticeArea
from . import document_storage
from .models import (
    Case,
    CaseDocument,
    CaseHearing,
    CaseStatus,
    CaseTeamMember,
    CaseUpdate,
    CaseUrgency,
    DocumentRequest,
    DocumentRequestItem,
    DocumentStatus,
    HearingStatus,
)


class CaseSerializer(serializers.ModelSerializer):
    """Read-only serializer matching OpenAPI schema Case (SYS-91, display names SYS-84/SYS-34)."""
    practice_area_id = serializers.IntegerField(read_only=True, allow_null=True)
    court_id = serializers.IntegerField(read_only=True, allow_null=True)
    court_name = serializers.CharField(source='court.name', read_only=True, allow_null=True, default=None)
    lawyer_id = serializers.UUIDField(read_only=True)
    lawyer_name = serializers.SerializerMethodField()
    client_id = serializers.UUIDField(read_only=True)
    client_name = serializers.CharField(source='client.user.full_name', read_only=True, allow_null=True, default=None)

    class Meta:
        model = Case
        fields = [
            'id',
            'case_no',
            'title',
            'category',
            'nature_tag',
            'practice_area_id',
            'court_id',
            'court_name',
            'bench',
            'jurisdiction',
            'lawyer_id',
            'lawyer_name',
            'client_id',
            'client_name',
            'opposing_party',
            'narrative',
            'status',
            'urgency',
            'filed_at',
            'next_hearing_at',
            'disposed_at',
            'final_judgment',
            'stamp_fee_bdt',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields

    def get_lawyer_name(self, obj):
        lawyer = getattr(obj, 'lawyer', None)
        if not lawyer:
            return None
        user = getattr(lawyer, 'user', None)
        if not user:
            return None
        honorific = (getattr(lawyer, 'honorific', None) or '').strip()
        full_name = (getattr(user, 'full_name', None) or '').strip()
        if not full_name:
            return honorific or None
        if honorific and not full_name.lower().startswith(honorific.lower()):
            return f"{honorific} {full_name}"
        return full_name


class CaseCreateSerializer(serializers.Serializer):
    """
    Validate lawyer case creation (POST /api/v1/cases/, SYS-34).

    case_no, lawyer_id, and status are strictly server-set and ignored if sent.
    """
    client_id = serializers.UUIDField()
    title = serializers.CharField(max_length=500, trim_whitespace=True)
    category = serializers.CharField(max_length=200, trim_whitespace=True)
    court_id = serializers.IntegerField(required=False, allow_null=True)
    practice_area_id = serializers.IntegerField(required=False, allow_null=True)
    nature_tag = serializers.CharField(max_length=120, required=False, allow_null=True, allow_blank=True)
    bench = serializers.CharField(max_length=255, required=False, allow_null=True, allow_blank=True)
    jurisdiction = serializers.CharField(max_length=255, required=False, allow_null=True, allow_blank=True)
    opposing_party = serializers.CharField(max_length=255, required=False, allow_null=True, allow_blank=True)
    narrative = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    urgency = serializers.ChoiceField(choices=CaseUrgency.choices, required=False, default=CaseUrgency.REGULAR)
    filed_at = serializers.DateField(required=False, allow_null=True)
    stamp_fee_bdt = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True, min_value=0)

    def validate_client_id(self, value):
        client = ClientProfile.objects.filter(user_id=value).first()
        if client is None:
            raise serializers.ValidationError('Client does not exist.')
        return client

    def validate_court_id(self, value):
        if value is None:
            return None
        court = Court.objects.filter(pk=value).first()
        if court is None:
            raise serializers.ValidationError('Court does not exist.')
        return court

    def validate_practice_area_id(self, value):
        if value is None:
            return None
        area = PracticeArea.objects.filter(pk=value).first()
        if area is None:
            raise serializers.ValidationError('Practice area does not exist.')
        return area

    def validate(self, attrs):
        from .services import lawyer_has_appointment_with_client

        lawyer = self.context.get('lawyer')
        client = attrs.pop('client_id')
        attrs['client'] = client

        if lawyer is not None and not lawyer_has_appointment_with_client(lawyer.user_id, client.user_id):
            raise serializers.ValidationError({
                'client_id': ['You can only open a case for your own client.'],
            })

        if 'court_id' in attrs:
            attrs['court'] = attrs.pop('court_id')
        if 'practice_area_id' in attrs:
            attrs['practice_area'] = attrs.pop('practice_area_id')

        for optional_text in ('nature_tag', 'bench', 'jurisdiction', 'opposing_party', 'narrative'):
            if optional_text in attrs and attrs[optional_text] == '':
                attrs[optional_text] = None

        return attrs


class CasePatchSerializer(serializers.Serializer):
    """
    Validate partial case edits (PATCH /api/v1/cases/<id>/, SYS-34).

    status, case_no, lawyer_id, and client_id are intentionally omitted so they
    cannot be changed via this endpoint (status changes belong to SYS-37).
    """
    title = serializers.CharField(max_length=500, trim_whitespace=True, required=False)
    category = serializers.CharField(max_length=200, trim_whitespace=True, required=False)
    court_id = serializers.IntegerField(required=False, allow_null=True)
    narrative = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    urgency = serializers.ChoiceField(choices=CaseUrgency.choices, required=False)

    def validate_court_id(self, value):
        if value is None:
            return None
        court = Court.objects.filter(pk=value).first()
        if court is None:
            raise serializers.ValidationError('Court does not exist.')
        return court

    def validate(self, attrs):
        if 'court_id' in attrs:
            attrs['court'] = attrs.pop('court_id')
        if 'narrative' in attrs and attrs['narrative'] == '':
            attrs['narrative'] = None
        return attrs


class CaseHearingSerializer(serializers.ModelSerializer):
    """Read-only serializer matching OpenAPI schema CaseHearing."""
    case_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = CaseHearing
        fields = [
            'id',
            'case_id',
            'hearing_at',
            'bench',
            'courtroom',
            'cause_list_item',
            'purpose',
            'status',
            'outcome',
            'created_at',
        ]
        read_only_fields = fields


class CaseHearingWriteSerializer(serializers.Serializer):
    """
    Validate POST (create) and PATCH (partial) of a hearing (SYS-35).

    Datetimes without an offset are read as Asia/Dhaka (settings.TIME_ZONE).
    case_id is always taken from the URL.
    """
    hearing_at = serializers.DateTimeField()
    bench = serializers.CharField(max_length=255, required=False, allow_null=True, allow_blank=True)
    courtroom = serializers.CharField(max_length=255, required=False, allow_null=True, allow_blank=True)
    cause_list_item = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=2147483647)
    purpose = serializers.CharField(max_length=2000, required=False, allow_null=True, allow_blank=True)
    status = serializers.ChoiceField(choices=HearingStatus.choices, required=False)
    outcome = serializers.CharField(max_length=5000, required=False, allow_null=True, allow_blank=True)

    def validate(self, attrs):
        for field in ('bench', 'courtroom', 'purpose', 'outcome'):
            if attrs.get(field) == '':
                attrs[field] = None

        hearing = self.instance
        old_status = hearing.status if hearing else None
        old_at = hearing.hearing_at if hearing else None
        new_status = attrs.get('status', old_status or HearingStatus.SCHEDULED)
        new_at = attrs.get('hearing_at', old_at)

        # Only a new or changed schedule must be in the future: the notes of a
        # hearing whose date has just passed can still be edited.
        schedule_changed = new_status != old_status or new_at != old_at
        if new_status == HearingStatus.SCHEDULED and schedule_changed and new_at <= timezone.now():
            raise serializers.ValidationError({
                'hearing_at': ['A scheduled hearing must be in the future.'],
            })
        return attrs


class CaseTeamMemberSerializer(serializers.ModelSerializer):
    """Read-only serializer for case_team_members (composite PK)."""
    case_id = serializers.UUIDField(read_only=True)
    user_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = CaseTeamMember
        fields = ['case_id', 'user_id', 'team_role']
        read_only_fields = fields


class CaseUpdateSerializer(serializers.ModelSerializer):
    """Read-only serializer matching OpenAPI schema CaseUpdate."""
    case_id = serializers.UUIDField(read_only=True)
    author_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = CaseUpdate
        fields = [
            'id',
            'case_id',
            'author_id',
            'message',
            'is_client_visible',
            'created_at',
        ]
        read_only_fields = fields


class CaseUpdateCreateSerializer(serializers.ModelSerializer):
    """
    Validate POST /api/v1/cases/<id>/updates/ (SYS-37).

    author_id and case_id are strictly read-only and must always be set
    server-side from the authenticated user and URL-scoped case.
    """
    case_id = serializers.UUIDField(read_only=True)
    author_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = CaseUpdate
        fields = [
            'id',
            'case_id',
            'author_id',
            'message',
            'is_client_visible',
            'created_at',
        ]
        read_only_fields = ['id', 'case_id', 'author_id', 'created_at']
        extra_kwargs = {'message': {'max_length': 5000}}


class CaseStatusChangeSerializer(serializers.Serializer):
    """
    Validate POST /api/v1/cases/<id>/status/ (SYS-37). The current case is the instance.

    db/schema.sql has no transition rule, so every status can follow every other
    one, including re-opening a disposed or closed case.
    """
    status = serializers.ChoiceField(choices=CaseStatus.choices)
    note = serializers.CharField(max_length=2000, required=False, allow_blank=True, allow_null=True)
    is_client_visible = serializers.BooleanField(required=False, default=True)

    def validate_status(self, value):
        if value == self.instance.status:
            raise serializers.ValidationError(f'The case is already "{self.instance.get_status_display()}".')
        return value


class CaseDocumentSerializer(serializers.ModelSerializer):
    """
    Read-only metadata serializer matching OpenAPI schema CaseDocument.
    Private file_url is never exposed; file_name is only the original name.
    """
    file_name = serializers.SerializerMethodField()
    uploaded_by_name = serializers.CharField(source='uploaded_by.full_name', read_only=True)
    case_id = serializers.UUIDField(read_only=True, allow_null=True)
    uploaded_by = serializers.UUIDField(source='uploaded_by_id', read_only=True)
    verified_by = serializers.UUIDField(source='verified_by_id', read_only=True, allow_null=True)

    class Meta:
        model = CaseDocument
        fields = [
            'id',
            'case_id',
            'uploaded_by',
            'uploaded_by_name',
            'title',
            'file_name',
            'category',
            'filed_by_party',
            'mime_type',
            'size_bytes',
            'page_count',
            'status',
            'verified_by',
            'verified_at',
            'review_note',
            'is_encrypted',
            'uploaded_at',
        ]
        read_only_fields = fields

    def get_file_name(self, obj):
        return document_storage.original_filename(obj)


class CaseDocumentUploadSerializer(serializers.Serializer):
    """
    Validate POST /api/v1/cases/<id>/documents/ (multipart, SYS-36).

    uploaded_by, status, case and file metadata are always set by the server.
    """
    file = serializers.FileField(max_length=255)
    title = serializers.CharField(max_length=255, required=False, allow_blank=True)
    category = serializers.CharField(max_length=100)
    filed_by_party = serializers.CharField(max_length=255, required=False, allow_blank=True)

    def validate_file(self, value):
        limit = settings.CASE_DOCUMENT_MAX_MB
        if value.size > limit * 1024 * 1024:
            raise serializers.ValidationError(f'The file is too large. The maximum size is {limit} MB.')
        mime_type = document_storage.detect_mime_type(value)
        if mime_type is None:
            raise serializers.ValidationError(
                'Unsupported file. Upload a real PDF, JPG, PNG or DOCX file.'
            )
        value.detected_mime_type = mime_type
        return value


class CaseDocumentReviewSerializer(serializers.Serializer):
    """
    Validate POST /api/v1/cases/<id>/documents/<doc_id>/verify/ (SYS-36).

    verified_by, verified_at, and uploaded_by are never accepted from clients.
    """
    status = serializers.ChoiceField(choices=[
        (DocumentStatus.VERIFIED.value, DocumentStatus.VERIFIED.label),
        (DocumentStatus.REJECTED.value, DocumentStatus.REJECTED.label),
    ])
    note = serializers.CharField(max_length=2000, required=False, allow_blank=True, allow_null=True)

    def validate_status(self, value):
        if self.instance is not None and value == self.instance.status:
            raise serializers.ValidationError(f'The document is already "{self.instance.get_status_display()}".')
        return value


class DocumentRequestItemSerializer(serializers.ModelSerializer):
    """Read-only serializer for document_request_items."""
    request_id = serializers.UUIDField(read_only=True)
    fulfilled_document_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = DocumentRequestItem
        fields = [
            'id',
            'request_id',
            'label',
            'priority',
            'fulfilled_document_id',
        ]
        read_only_fields = fields


class DocumentRequestSerializer(serializers.ModelSerializer):
    """Read-only serializer for document_requests."""
    requested_by = serializers.UUIDField(source='requested_by_id', read_only=True)
    recipient_user_id = serializers.UUIDField(read_only=True, allow_null=True)
    case_id = serializers.UUIDField(read_only=True, allow_null=True)
    channels = serializers.SerializerMethodField()
    items = DocumentRequestItemSerializer(many=True, read_only=True)

    class Meta:
        model = DocumentRequest
        fields = [
            'id',
            'requested_by',
            'recipient_type',
            'recipient_user_id',
            'recipient_name',
            'case_id',
            'status',
            'due_at',
            'channels',
            'created_at',
            'items',
        ]
        read_only_fields = fields

    def get_channels(self, obj):
        return obj.get_channels_list()
