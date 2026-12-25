"""
Serializers for the cases app (SYS-91).

All read serializers match docs/api/openapi.yaml and expose only safe metadata
(case_documents.file_url is intentionally never returned).
Server-controlled fields (author_id, uploaded_by, verified_by, verified_at,
lawyer_id, next_hearing_at, timestamps) are strictly read-only.
"""
from rest_framework import serializers

from .models import (
    Case,
    CaseDocument,
    CaseHearing,
    CaseTeamMember,
    CaseUpdate,
    DocumentRequest,
    DocumentRequestItem,
    DocumentStatus,
)


class CaseSerializer(serializers.ModelSerializer):
    """Read-only serializer matching OpenAPI schema Case (SYS-91, display names SYS-84)."""
    practice_area_id = serializers.IntegerField(read_only=True, allow_null=True)
    court_id = serializers.IntegerField(read_only=True, allow_null=True)
    court_name = serializers.CharField(source='court.name', read_only=True, allow_null=True, default=None)
    lawyer_id = serializers.UUIDField(read_only=True)
    lawyer_name = serializers.SerializerMethodField()
    client_id = serializers.UUIDField(read_only=True)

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
    Write serializer foundation for SYS-37.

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


class CaseDocumentSerializer(serializers.ModelSerializer):
    """
    Read-only metadata serializer matching OpenAPI schema CaseDocument.
    Private file_url is never exposed.
    """
    case_id = serializers.UUIDField(read_only=True, allow_null=True)
    uploaded_by = serializers.UUIDField(source='uploaded_by_id', read_only=True)
    verified_by = serializers.UUIDField(source='verified_by_id', read_only=True, allow_null=True)

    class Meta:
        model = CaseDocument
        fields = [
            'id',
            'case_id',
            'uploaded_by',
            'title',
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


class CaseDocumentReviewSerializer(serializers.Serializer):
    """
    Write serializer foundation for SYS-36 document verification/review.

    verified_by, verified_at, and uploaded_by are never accepted from clients.
    """
    status = serializers.ChoiceField(choices=DocumentStatus.choices)
    review_note = serializers.CharField(required=False, allow_blank=True, allow_null=True)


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
