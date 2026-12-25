import React, { useState } from 'react';
import { AlertTriangle, X } from 'lucide-react';
import { cancelAppointment } from '../../../api/appointments';

export default function CancelAppointmentModal({ appointment, onClose, onCancelled }) {
  const [reason, setReason] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  if (!appointment) return null;

  const handleSubmit = async (e) => {
    e.preventDefault();
    const trimmed = reason.trim();
    if (trimmed.length < 5) {
      setError('Please enter a cancellation reason (at least 5 characters).');
      return;
    }

    setSubmitting(true);
    setError('');
    try {
      const result = await cancelAppointment(appointment.id, trimmed);
      onCancelled(result.appointment, result.isMock);
    } catch (err) {
      setError(
        err?.data?.detail ||
          err?.message ||
          'Could not cancel this appointment. It may have already started.'
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="appts-modal-overlay" onClick={onClose}>
      <div className="appts-modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true">
        <div className="appts-modal-header">
          <div>
            <h2>Cancel Appointment</h2>
            <div style={{ fontSize: 13, color: 'var(--mut)', marginTop: 4 }}>
              {appointment.lawyer_honorific ? `${appointment.lawyer_honorific} ` : ''}
              {appointment.lawyer_name} ·{' '}
              {new Date(appointment.scheduled_start).toLocaleString('en-BD', {
                weekday: 'short',
                day: 'numeric',
                month: 'short',
                hour: '2-digit',
                minute: '2-digit',
              })}
            </div>
          </div>
          <button type="button" className="appts-modal-close" onClick={onClose} aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <div className="appts-alert error" style={{ background: 'rgba(245, 158, 11, 0.1)', borderColor: 'rgba(245, 158, 11, 0.35)', color: '#fde68a' }}>
          <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>
            Cancellation is only allowed before the scheduled start time. Cancelling frees this slot so others can book it.
          </span>
        </div>

        {error && (
          <div className="appts-alert error">
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="appts-field">
            <label className="appts-field-label" htmlFor="cancel-reason-input">
              Reason for cancellation (required, min 5 characters)
            </label>
            <textarea
              id="cancel-reason-input"
              rows={3}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="e.g., Schedule conflict with another hearing date."
              required
            />
          </div>

          <div className="appts-modal-footer">
            <button type="button" className="appts-btn ghost" onClick={onClose} disabled={submitting}>
              Keep Appointment
            </button>
            <button type="submit" className="appts-btn danger" disabled={submitting}>
              {submitting ? 'Cancelling...' : 'Confirm Cancellation'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
