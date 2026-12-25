import React from 'react';
import { getBadgeMeta, getDetailedStatusLabel } from '../../../api/appointments';

/**
 * Displays simplified status badge (`pending` / `confirmed` / `declined` / `cancelled` / `completed`)
 * with tooltip revealing the exact SRS 7.7 / OpenAPI schema status.
 */
export default function AppointmentStatusBadge({ status, showDetail = false }) {
  const badge = getBadgeMeta(status);
  const detailLabel = getDetailedStatusLabel(status);

  return (
    <span className={`appts-badge ${badge.tone}`} title={`SRS state: ${status} — ${detailLabel}`}>
      <span className="appts-badge-dot" aria-hidden="true" />
      <span>{badge.label}</span>
      {showDetail && status && status !== badge.key && (
        <span style={{ opacity: 0.75, fontWeight: 500 }}>({detailLabel})</span>
      )}
    </span>
  );
}
