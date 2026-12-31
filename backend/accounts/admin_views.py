import json

from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .models import User
from .tokens import revoke_all_for_user
from django.db import connection
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsPlatformAdmin


def rows(sql):
    with connection.cursor() as cursor:
        cursor.execute(sql)
        names = [c[0] for c in cursor.description]
        return [dict(zip(names, r)) for r in cursor.fetchall()]

def clients():
    return User.objects.filter(role="client", deleted_at__isnull=True)


def client_data(user):
    profile = getattr(user, "client_profile", None)
    nid = (profile and profile.nid_number) or ""
    return {
        "id": str(user.id),
        "full_name": user.full_name,
        "email": user.email,
        "phone": user.phone,
        "status": user.status,
        "joined": user.created_at,
        "suspended_reason": user.suspended_reason,
        "district": profile.district if profile else None,
        "address": profile.address if profile else None,
        "organization": profile.organization_name if profile else None,
        "nid": f"•••• {nid[-4:]}" if nid else None,
    }


class AdminDashboardView(APIView):
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        return Response({
            "stats": rows("SELECT * FROM v_admin_overview")[0],
            "monthly": rows("""
                SELECT to_char(m, 'Mon') AS month,
                  (SELECT count(*) FROM cases c
                    WHERE c.filed_at >= m AND c.filed_at < m + interval '1 month') AS cases,
                  (SELECT count(*) FROM appointments a
                    WHERE a.scheduled_start >= m
                      AND a.scheduled_start < m + interval '1 month') AS consultations
                FROM generate_series(
                  date_trunc('month', current_date) - interval '5 months',
                  date_trunc('month', current_date), interval '1 month') AS m
                ORDER BY m
            """),
            "top_lawyers": rows("""
                SELECT lawyer_id, full_name, bar_council_no, avg_rating,
                       review_count, practice_areas
                FROM v_lawyer_search
                ORDER BY avg_rating DESC, review_count DESC LIMIT 4
            """),
            "domains": rows("""
                SELECT p.name_en AS name, count(*) AS total
                FROM cases c JOIN practice_areas p ON p.id = c.practice_area_id
                GROUP BY p.name_en ORDER BY total DESC
            """),
            "finance": rows("""
                SELECT COALESCE(sum(amount), 0) AS gross,
                       COALESCE(sum(lawyer_payout), 0) AS lawyer_share,
                       COALESCE(sum(platform_fee), 0) AS platform_fee
                FROM payments WHERE status = 'succeeded'
            """)[0],
        })

class ClientListView(APIView):
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        found = clients().select_related("client_profile").order_by("-created_at")
        q = request.query_params.get("q", "").strip()
        if q:
            found = found.filter(
                Q(full_name__icontains=q) | Q(email__icontains=q) | Q(phone__icontains=q))
        if request.query_params.get("status"):
            found = found.filter(status=request.query_params["status"])
        page = Paginator(found, 12).get_page(request.query_params.get("page"))
        return Response({
            "results": [client_data(u) for u in page],
            "count": page.paginator.count,
            "page": page.number,
            "pages": page.paginator.num_pages,
            "stats": {
                "total": clients().count(),
                "active": clients().filter(status="active").count(),
                "suspended": clients().filter(status="suspended").count(),
                "new_today": clients().filter(created_at__date=timezone.localdate()).count(),
            },
        })


class ClientDetailView(APIView):
    permission_classes = [IsPlatformAdmin]

    def get(self, request, pk):
        user = get_object_or_404(clients(), pk=pk)
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT (SELECT count(*) FROM cases WHERE client_id = %s),
                       (SELECT count(*) FROM appointments WHERE client_id = %s),
                       (SELECT COALESCE(sum(amount), 0) FROM payments
                         WHERE client_id = %s AND status = 'succeeded')
            """, [str(pk)] * 3)
            cases, appointments, paid = cursor.fetchone()
        return Response({**client_data(user), "cases": cases,
                         "appointments": appointments, "paid": paid})


class ClientActionView(APIView):
    permission_classes = [IsPlatformAdmin]

    def post(self, request, pk, action):
        reason = str(request.data.get("reason", "")).strip()[:500]
        if action not in ("suspend", "reinstate", "remove"):
            return Response({"detail": "Unknown action."}, status=404)
        if action != "reinstate" and not reason:
            return Response({"detail": "A reason is required."}, status=400)

        with transaction.atomic():
            user = get_object_or_404(clients().select_for_update(), pk=pk)
            if action == "reinstate":
                if user.status != "suspended":
                    return Response({"detail": "This account is not suspended."}, status=400)
                user.status = "active"
                user.suspended_reason = None
                user.suspended_by = None
            else:
                user.status = "suspended" if action == "suspend" else "deactivated"
                user.suspended_reason = reason
                user.suspended_by = request.user
                if action == "remove":
                    user.deleted_at = timezone.now()
                revoke_all_for_user(user.id)
            user.save(update_fields=[
                "status", "suspended_reason", "suspended_by", "deleted_at", "updated_at"])
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO audit_logs (actor_id, actor_role, action, entity_type, entity_id, metadata) "
                    "VALUES (%s, 'admin', %s, 'user', %s, %s::jsonb)",
                    [str(request.user.id), f"client.{action}", str(pk), json.dumps({"reason": reason})])
        return Response(client_data(user))

class VerificationStatsView(APIView):
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        return Response(rows("""
            SELECT
              (SELECT count(*) FROM lawyer_profiles
                WHERE verification_status = 'pending') AS pending,
              (SELECT count(*) FROM lawyer_profiles
                WHERE verification_status = 'approved') AS verified,
              (SELECT count(DISTINCT lawyer_id) FROM lawyer_verification_documents
                WHERE status = 'rejected'
                  AND reviewed_at >= date_trunc('month', now())) AS rejected_this_month,
              (SELECT round((avg(extract(epoch FROM reviewed_at - submitted_at)) / 3600)::numeric, 1)
                 FROM lawyer_verification_documents
                WHERE reviewed_at IS NOT NULL) AS avg_review_hours
        """)[0])