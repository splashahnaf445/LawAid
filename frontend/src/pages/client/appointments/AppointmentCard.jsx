import React, { useState } from 'react';
import {
  Building2,
  Calendar,
  ChevronDown,
  ChevronUp,
  Clock,
  Lock,
  MessageSquare,
  Phone,
  Video,
  XCircle,
} from 'lucide-react';
import {
  canCancelAppointment,
  formatFeeBDT,
  getAppointmentHistory,
  getDetailedStatusLabel,
  getFormatMeta,
} from '../../../api/appointments';
import AppointmentStatusBadge from './AppointmentStatusBadge';

const FORMAT_ICONS = {
  video: Video,
  audio: Phone,
  chat: MessageSquare,
  in_person: Building2,
};

function formatDate(iso) {
  return new Date(iso).toLocaleDateString('en-BD', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  });
}

function formatTimeRange(startIso, endIso) {
  const opts = { hour: '2-digit', minute: '2-digit' };
  const s = new Date(startIso).toLocaleTimeString('en-BD', opts);
  const e = new Date(endIso).toLocaleTimeString('en-BD', opts);
  return `${s} – ${e}`;
}

function getInitials(name = 'A') {
  return name
    .split(' ')
    .filter(Boolean)
    .map((part) => part[0])
    .slice(0, 2)
    .join('')
    .toUpperCase();
}

export default function AppointmentCard({ appointment, onRequestCancel }) {
  const [showHistory, setShowHistory] = useState(false);
  const [history, setHistory] = useState([]);
  const [historyLoading, setHistoryLoading] = useState(false);

  const fmtMeta = getFormatMeta(appointment.format);
  const FormatIcon = FORMAT_ICONS[appointment.format] || Video;
  const cancellable = canCancelAppointment(appointment);
  const hasStarted = new Date() >= new Date(appointment.scheduled_start);
  const isFinal = ['completed', 'payment_released', 'reviewed', 'closed', 'cancelled', 'declined', 'expired', 'refunded'].includes(
    appointment.status
  );

  const handleToggleHistory = async () => {
    const next = !showHistory;
    setShowHistory(next);
    if (next && history.length === 0) {
      setHistoryLoading(true);
      try {
        const data = await getAppointmentHistory(appointment.id);
        setHistory(Array.isArray(data) ? data : []);
      } catch {
        setHistory([]);
      } finally {
        setHistoryLoading(false);
      }
    }
  };

  return (
    <article className="appts-card">
      <div className="appts-card-top">
        <div className="appts-lawyer">
          <div className="appts-avatar">{getInitials(appointment.lawyer_name)}</div>
          <div>
            <div className="appts-lawyer-name">
              <span>
                {appointment.lawyer_honorific ? `${appointment.lawyer_honorific} ` : ''}
                {appointment.lawyer_name || 'Verified Advocate'}
              </span>
            </div>
            <div className="appts-lawyer-sub">
              {appointment.lawyer_headline || 'Verified Advocate'}
              {appointment.lawyer_bar_council_no ? ` · Bar ${appointment.lawyer_bar_council_no}` : ''}
            </div>
          </div>
        </div>

        <div className="appts-status-wrap">
          <AppointmentStatusBadge status={appointment.status} />
          <span className="appts-status-hint">{getDetailedStatusLabel(appointment.status)}</span>
        </div>
      </div>

      <div className="appts-meta-grid">
        <div className="appts-meta-item">
          <span className="appts-meta-label">
            <Calendar size={12} /> Date
          </span>
          <span className="appts-meta-value">{formatDate(appointment.scheduled_start)}</span>
        </div>
        <div className="appts-meta-item">
          <span className="appts-meta-label">
            <Clock size={12} /> Time
          </span>
          <span className="appts-meta-value">
            {formatTimeRange(appointment.scheduled_start, appointment.scheduled_end)}
          </span>
        </div>
        <div className="appts-meta-item">
          <span className="appts-meta-label">
            <FormatIcon size={12} /> Mode / Format
          </span>
          <span className="appts-meta-value">{fmtMeta.displayLabel}</span>
        </div>
        <div className="appts-meta-item">
          <span className="appts-meta-label">Fee</span>
          <span className="appts-meta-value">{formatFeeBDT(appointment.fee_amount)}</span>
        </div>
      </div>

      {appointment.issue_summary && (
        <p className="appts-summary">
          <strong>Case summary:</strong> {appointment.issue_summary}
        </p>
      )}

      {appointment.format === 'in_person' && appointment.lawyer_chamber_address && (
        <p className="appts-summary" style={{ fontSize: 13 }}>
          <strong>Chamber:</strong> {appointment.lawyer_chamber_address}
        </p>
      )}

      {appointment.cancel_reason && (
        <div className="appts-cancel-reason">
          <strong>{appointment.status === 'declined' ? 'Decline reason:' : 'Cancellation reason:'}</strong>{' '}
          {appointment.cancel_reason}
        </div>
      )}

      <div className="appts-card-footer">
        <button type="button" className="appts-btn ghost sm" onClick={handleToggleHistory}>
          {showHistory ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          <span>{showHistory ? 'Hide status history' : 'Status history'}</span>
        </button>

        <div className="appts-card-actions">
          {cancellable ? (
            <button
              type="button"
              className="appts-btn danger sm"
              onClick={() => onRequestCancel(appointment)}
            >
              <XCircle size={14} />
              <span>Cancel appointment</span>
            </button>
          ) : (
            !isFinal &&
            hasStarted && (
              <span className="appts-lock-hint">
                <Lock size={13} /> Cancellation closed (start time passed)
              </span>
            )
          )}
        </div>
      </div>

      {showHistory && (
        <div className="appts-history">
          <div className="appts-history-title">SRS State History</div>
          {historyLoading ? (
            <div style={{ fontSize: 12, color: 'var(--mut)' }}>Loading history...</div>
          ) : history.length === 0 ? (
            <div style={{ fontSize: 12, color: 'var(--mut)' }}>No history entries recorded yet.</div>
          ) : (
            history.map((entry) => (
              <div key={entry.id} className="appts-history-item">
                <div>
                  <strong>{getDetailedStatusLabel(entry.to_status)}</strong>
                  {entry.from_status && (
                    <span style={{ color: 'var(--mut)' }}>
                      {' '}
                      (from {entry.from_status})
                    </span>
                  )}
                  {entry.note && <div style={{ color: 'var(--mut)' }}>{entry.note}</div>}
                </div>
                <div style={{ color: 'var(--mut)', whiteSpace: 'nowrap' }}>
                  {new Date(entry.changed_at).toLocaleString('en-BD', {
                    day: 'numeric',
                    month: 'short',
                    hour: '2-digit',
                    minute: '2-digit',
                  })}
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </article>
  );
}
