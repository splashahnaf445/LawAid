import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  Building2,
  Calendar,
  Globe,
  MessageSquare,
  Phone,
  ShieldCheck,
  Video,
  X,
} from 'lucide-react';
import {
  CONSULTATION_MODES,
  bookAppointment,
  formatFeeBDT,
  getFormatMeta,
  listLawyerOpenSlots,
} from '../../../api/appointments';
import './appointments.css';

const ONLINE_FORMAT_ICONS = {
  video: Video,
  audio: Phone,
  chat: MessageSquare,
};

function getLawyerId(lawyer) {
  return lawyer?.lawyer_id ?? lawyer?.id ?? lawyer?.user_id ?? lawyer?.user?.id;
}

function groupSlotsByDate(slots) {
  const groups = new Map();
  for (const slot of slots) {
    const key = new Date(slot.starts_at).toLocaleDateString('en-BD', {
      weekday: 'long',
      day: 'numeric',
      month: 'short',
      year: 'numeric',
    });
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(slot);
  }
  return Array.from(groups.entries());
}

/**
 * Booking form modal (opened from a lawyer profile or `/client/appointments`).
 * Enforces OpenAPI `AppointmentCreate`: { lawyer_id, slot_id, format, issue_summary }.
 * UI maps Online -> video | audio | chat, In-Person -> in_person.
 */
export default function BookingFormModal({ lawyer, onClose, onBooked }) {
  const lawyerId = getLawyerId(lawyer);

  const [slots, setSlots] = useState([]);
  const [slotsLoading, setSlotsLoading] = useState(true);
  const [isMockSlots, setIsMockSlots] = useState(false);

  const [selectedSlotId, setSelectedSlotId] = useState('');
  const [selectedMode, setSelectedMode] = useState('online');
  const [selectedFormat, setSelectedFormat] = useState('video');
  const [issueSummary, setIssueSummary] = useState('');

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  const loadSlots = async () => {
    if (!lawyerId) return;
    setSlotsLoading(true);
    setError('');
    try {
      const { slots: fetched, isMock } = await listLawyerOpenSlots(lawyerId);
      setSlots(fetched);
      setIsMockSlots(isMock);
      if (fetched.length > 0 && !fetched.some((s) => s.id === selectedSlotId)) {
        setSelectedSlotId(fetched[0].id);
      } else if (fetched.length === 0) {
        setSelectedSlotId('');
      }
    } catch (err) {
      setError(err?.data?.detail || err?.message || 'Unable to load available slots.');
    } finally {
      setSlotsLoading(false);
    }
  };

  useEffect(() => {
    loadSlots();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lawyerId]);

  const selectedSlot = useMemo(
    () => slots.find((s) => s.id === selectedSlotId) || null,
    [slots, selectedSlotId]
  );

  const allowedFormats = useMemo(() => {
    if (!selectedSlot || !Array.isArray(selectedSlot.formats) || selectedSlot.formats.length === 0) {
      return ['video', 'audio', 'chat', 'in_person'];
    }
    return selectedSlot.formats;
  }, [selectedSlot]);

  const onlineAllowed = allowedFormats.some((f) => ['video', 'audio', 'chat'].includes(f));
  const inPersonAllowed = allowedFormats.includes('in_person');

  // Keep selectedMode & selectedFormat valid when slot changes.
  useEffect(() => {
    if (selectedMode === 'online' && !onlineAllowed && inPersonAllowed) {
      setSelectedMode('in_person');
      setSelectedFormat('in_person');
      return;
    }
    if (selectedMode === 'in_person' && !inPersonAllowed && onlineAllowed) {
      setSelectedMode('online');
      const firstOnline = allowedFormats.find((f) => ['video', 'audio', 'chat'].includes(f));
      if (firstOnline) setSelectedFormat(firstOnline);
      return;
    }
    if (!allowedFormats.includes(selectedFormat)) {
      if (selectedMode === 'in_person' && inPersonAllowed) {
        setSelectedFormat('in_person');
      } else {
        const first = allowedFormats.find((f) => ['video', 'audio', 'chat'].includes(f)) || allowedFormats[0];
        if (first) setSelectedFormat(first);
      }
    }
  }, [allowedFormats, onlineAllowed, inPersonAllowed, selectedMode, selectedFormat]);

  const groupedSlots = useMemo(() => groupSlotsByDate(slots), [slots]);

  const handleModeChange = (modeKey) => {
    setSelectedMode(modeKey);
    if (modeKey === 'in_person') {
      setSelectedFormat('in_person');
    } else if (!['video', 'audio', 'chat'].includes(selectedFormat) || !allowedFormats.includes(selectedFormat)) {
      const firstOnline = allowedFormats.find((f) => ['video', 'audio', 'chat'].includes(f)) || 'video';
      setSelectedFormat(firstOnline);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!selectedSlotId) {
      setError('Please select an available time slot.');
      return;
    }

    setSubmitting(true);
    setError('');
    try {
      const payload = {
        lawyer_id: lawyerId,
        slot_id: selectedSlotId,
        format: selectedFormat,
        issue_summary: issueSummary.trim(),
      };
      const { appointment, isMock } = await bookAppointment(payload, lawyer);
      onBooked(appointment, isMock);
    } catch (err) {
      setError(
        err?.data?.detail ||
          err?.message ||
          'Could not complete booking. Please try another slot.'
      );
      if (err?.status === 409) {
        // Refresh free slots immediately after a double-booking conflict.
        loadSlots();
      }
    } finally {
      setSubmitting(false);
    }
  };

  if (!lawyer) return null;

  return (
    <div className="appts-modal-overlay" onClick={onClose}>
      <div className="appts-modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true">
        <div className="appts-modal-header">
          <div>
            <h2>Book Consultation</h2>
            <div style={{ fontSize: 13, color: 'var(--mut)', marginTop: 4 }}>
              Reserve a verified advocate slot. New bookings start as <strong>pending</strong>.
            </div>
          </div>
          <button type="button" className="appts-modal-close" onClick={onClose} aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <div className="appts-lawyer-banner">
          <div>
            <div style={{ fontWeight: 700, fontSize: 15, display: 'flex', alignItems: 'center', gap: 6 }}>
              <span>
                {lawyer.honorific ? `${lawyer.honorific} ` : ''}
                {lawyer.full_name}
              </span>
              <ShieldCheck size={15} color="#34d399" />
            </div>
            <div style={{ fontSize: 12, color: 'var(--mut)', marginTop: 2 }}>
              {lawyer.headline || 'Verified Advocate'}
              {lawyer.bar_council_no ? ` · Bar ${lawyer.bar_council_no}` : ''}
            </div>
          </div>
          <div style={{ textAlign: 'right' }}>
            <div style={{ fontSize: 11, color: 'var(--mut)', textTransform: 'uppercase' }}>Fee</div>
            <div style={{ fontSize: 16, fontWeight: 800, color: 'var(--amber)' }}>
              {formatFeeBDT(lawyer.consultation_fee)}
            </div>
          </div>
        </div>

        {isMockSlots && (
          <div className="appts-banner" style={{ marginBottom: 14, padding: '8px 12px', fontSize: 12 }}>
            <div className="appts-banner-left">
              <AlertCircle size={14} />
              <span>Preview mode: showing mock open slots because the API server is offline.</span>
            </div>
          </div>
        )}

        {error && (
          <div className="appts-alert error">
            <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit}>
          {/* Slot Selection */}
          <div className="appts-field">
            <label className="appts-field-label">
              <Calendar size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
              1. Select an Available Slot
            </label>
            {slotsLoading ? (
              <div style={{ color: 'var(--mut)', fontSize: 13 }}>Loading open slots...</div>
            ) : slots.length === 0 ? (
              <div className="appts-alert error" style={{ marginBottom: 0 }}>
                <span>No open slots are currently available for this advocate. Please check back later.</span>
              </div>
            ) : (
              groupedSlots.map(([dateLabel, items]) => (
                <div key={dateLabel} className="appts-slot-group">
                  <div className="appts-slot-date">{dateLabel}</div>
                  <div className="appts-slot-grid">
                    {items.map((slot) => {
                      const timeStr = new Date(slot.starts_at).toLocaleTimeString('en-BD', {
                        hour: '2-digit',
                        minute: '2-digit',
                      });
                      const isSelected = slot.id === selectedSlotId;
                      return (
                        <button
                          key={slot.id}
                          type="button"
                          className={`appts-slot-btn ${isSelected ? 'selected' : ''}`}
                          onClick={() => setSelectedSlotId(slot.id)}
                        >
                          {timeStr}
                        </button>
                      );
                    })}
                  </div>
                </div>
              ))
            )}
          </div>

          {/* Consultation Mode (Online / In-Person) -> Schema format (video / audio / chat / in_person) */}
          <div className="appts-field">
            <label className="appts-field-label">2. Consultation Mode</label>
            <div className="appts-mode-grid">
              {CONSULTATION_MODES.map((mode) => {
                const disabled = mode.key === 'online' ? !onlineAllowed : !inPersonAllowed;
                const Icon = mode.key === 'online' ? Globe : Building2;
                return (
                  <button
                    key={mode.key}
                    type="button"
                    disabled={disabled}
                    className={`appts-mode-btn ${selectedMode === mode.key ? 'selected' : ''}`}
                    onClick={() => handleModeChange(mode.key)}
                  >
                    <strong>
                      <Icon size={15} /> {mode.label}
                    </strong>
                    <span>{disabled ? 'Not offered for this slot' : mode.description}</span>
                  </button>
                );
              })}
            </div>

            {selectedMode === 'online' && (
              <div className="appts-format-grid">
                {['video', 'audio', 'chat'].map((fmt) => {
                  const meta = getFormatMeta(fmt);
                  const Icon = ONLINE_FORMAT_ICONS[fmt];
                  const disabled = !allowedFormats.includes(fmt);
                  return (
                    <button
                      key={fmt}
                      type="button"
                      disabled={disabled}
                      className={`appts-format-btn ${selectedFormat === fmt ? 'selected' : ''}`}
                      onClick={() => setSelectedFormat(fmt)}
                    >
                      <Icon size={16} />
                      <span>{meta.label}</span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {/* Short Case Summary */}
          <div className="appts-field">
            <label className="appts-field-label" htmlFor="booking-issue-summary">
              3. Short Case Summary
            </label>
            <textarea
              id="booking-issue-summary"
              rows={3}
              maxLength={1000}
              value={issueSummary}
              onChange={(e) => setIssueSummary(e.target.value)}
              placeholder="Briefly describe your legal issue so the advocate can prepare..."
            />
          </div>

          <div className="appts-modal-footer">
            <button type="button" className="appts-btn ghost" onClick={onClose} disabled={submitting}>
              Cancel
            </button>
            <button
              type="submit"
              className="appts-btn"
              disabled={submitting || slotsLoading || !selectedSlotId}
            >
              {submitting ? 'Booking...' : 'Confirm Booking'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
