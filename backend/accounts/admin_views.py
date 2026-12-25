from django.db import connection
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsPlatformAdmin


def rows(sql):
    with connection.cursor() as cursor:
        cursor.execute(sql)
        names = [c[0] for c in cursor.description]
        return [dict(zip(names, r)) for r in cursor.fetchall()]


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