import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  acceptAppointment,
  declineAppointment,
  listMyLawyerAppointments,
  rescheduleAppointment,
} from '../../api/appointments';
import { extractApiError, listMySlots } from '../../api/slots';

const dhakaFormatter = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Dhaka',
  weekday: 'short',
  day: '2-digit',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hour12: true,
});

function formatDhaka(isoString) {
  try {
    return dhakaFormatter.format(new Date(isoString));
  } catch {
    return isoString;
  }
}

function statusPillClass(status) {
  if (['confirmed', 'completed', 'payment_released', 'reviewed'].includes(status)) return 'pill g';
  if (['declined', 'cancelled', 'expired', 'refunded', 'disputed'].includes(status)) return 'pill r';
  return 'pill';
}

function humanStatus(status) {
  return String(status || '').replace(/_/g, ' ');
}

export default function LawyerAppointments() {
  const [appointments, setAppointments] = useState([]);
  const [freeSlots, setFreeSlots] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [busyId, setBusyId] = useState(null);

  // Per-row action UI state
  const [activeAction, setActiveAction] = useState({}); // { [id]: 'decline' | 'reschedule' }
  const [reasons, setReasons] = useState({});           // { [id]: string }
  const [selectedSlot, setSelectedSlot] = useState({}); // { [id]: slotId }

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [apptRes, slotRes] = await Promise.all([
        listMyLawyerAppointments(),
        listMySlots(),
      ]);
      const items = Array.isArray(apptRes) ? apptRes : (apptRes?.results || []);
      setAppointments(items);

      const nowMs = Date.now();
      const openFuture = (Array.isArray(slotRes) ? slotRes : []).filter(
        (s) => !s.is_booked && new Date(s.starts_at).getTime() > nowMs
      );
      setFreeSlots(openFuture);
    } catch (err) {
      setError(extractApiError(err, 'Could not load appointments.'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  function openPanel(id, kind) {
    setError('');
    setSuccess('');
    setActiveAction((prev) => ({ ...prev, [id]: prev[id] === kind ? null : kind }));
  }

  async function handleAccept(id) {
    setError('');
    setSuccess('');
    setBusyId(id);
    try {
      await acceptAppointment(id);
      setSuccess('Appointment confirmed.');
      setActiveAction((prev) => ({ ...prev, [id]: null }));
      await loadData();
    } catch (err) {
      setError(extractApiError(err, 'Could not accept appointment.'));
    } finally {
      setBusyId(null);
    }
  }

  async function handleDecline(id) {
    const reason = (reasons[id] || '').trim();
    if (reason.length < 5) {
      setError('Please enter a decline reason (at least 5 characters).');
      return;
    }
    setError('');
    setSuccess('');
    setBusyId(id);
    try {
      await declineAppointment(id, reason);
      setSuccess('Appointment declined.');
      setActiveAction((prev) => ({ ...prev, [id]: null }));
      setReasons((prev) => ({ ...prev, [id]: '' }));
      await loadData();
    } catch (err) {
      setError(extractApiError(err, 'Could not decline appointment.'));
    } finally {
      setBusyId(null);
    }
  }

  async function handleReschedule(id) {
    const slotId = selectedSlot[id];
    if (!slotId) {
      setError('Select one of your free future slots to propose.');
      return;
    }
    setError('');
    setSuccess('');
    setBusyId(id);
    try {
      await rescheduleAppointment(id, slotId);
      setSuccess('Reschedule proposal sent to the client.');
      setActiveAction((prev) => ({ ...prev, [id]: null }));
      await loadData();
    } catch (err) {
      setError(extractApiError(err, 'Could not reschedule appointment.'));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <main className="portal">
      <div className="row" style={{ marginBottom: 20 }}>
        <div>
          <h1 style={{ margin: 0 }}>Appointments &amp; Requests</h1>
          <p style={{ marginTop: 6 }}>
            Accept, decline, or propose a new slot for client consultation requests (Asia/Dhaka).
          </p>
        </div>
        <div className="row" style={{ gap: 8 }}>
          <Link className="btn ghost sm" to="/lawyer/availability">Manage Slots</Link>
          <Link className="btn ghost sm" to="/lawyer/dashboard">← Back to Dashboard</Link>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="portal-card"
          style={{ borderColor: 'var(--r)', color: 'var(--r)', marginBottom: 16, fontWeight: 500 }}
        >
          {error}
        </div>
      )}
      {success && (
        <div
          role="status"
          className="portal-card"
          style={{ borderColor: 'var(--ok)', color: 'var(--ok)', marginBottom: 16, fontWeight: 500 }}
        >
          {success}
        </div>
      )}

      <div className="row" style={{ marginBottom: 12 }}>
        <h2 style={{ margin: 0, fontSize: 18 }}>Bookings ({appointments.length})</h2>
        <button className="btn ghost sm" type="button" onClick={loadData} disabled={loading}>
          Refresh
        </button>
      </div>

      {loading ? (
        <p>Loading appointments...</p>
      ) : appointments.length === 0 ? (
        <div className="portal-card" style={{ fontWeight: 400, color: 'var(--mut)' }}>
          No booking requests or appointments yet.
        </div>
      ) : (
        <div className="grid">
          {appointments.map((appt) => {
            const canAccept = appt.status === 'awaiting_lawyer';
            const canDecline = appt.status === 'awaiting_lawyer';
            const canReschedule = appt.status === 'awaiting_lawyer' || appt.status === 'confirmed';
            const panel = activeAction[appt.id];
            const isBusy = busyId === appt.id;

            return (
              <div key={appt.id} className="portal-card" style={{ fontWeight: 400 }}>
                <div className="row" style={{ alignItems: 'flex-start' }}>
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 16 }}>
                      {appt.client_name || 'Client'}
                    </div>
                    <div style={{ marginTop: 4 }}>
                      {formatDhaka(appt.scheduled_start)} — {formatDhaka(appt.scheduled_end)}
                    </div>
                    <div style={{ marginTop: 6, display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                      <span className={statusPillClass(appt.status)}>{humanStatus(appt.status)}</span>
                      <span className="pill">{String(appt.format || '').replace('_', ' ')}</span>
                      <span className="pill">
                        {appt.is_free ? 'Free' : `${appt.fee_amount} BDT`}
                      </span>
                    </div>
                    {appt.issue_summary && (
                      <p style={{ marginTop: 10, marginBottom: 0 }}>{appt.issue_summary}</p>
                    )}
                    {appt.cancel_reason && (
                      <small style={{ display: 'block', marginTop: 6 }}>
                        Reason: {appt.cancel_reason}
                      </small>
                    )}
                  </div>

                  <div className="row" style={{ gap: 8 }}>
                    {canAccept && (
                      <button
                        type="button"
                        className="btn sm"
                        disabled={isBusy}
                        onClick={() => handleAccept(appt.id)}
                      >
                        {isBusy ? 'Working...' : 'Accept'}
                      </button>
                    )}
                    {canReschedule && (
                      <button
                        type="button"
                        className="btn ghost sm"
                        disabled={isBusy}
                        onClick={() => openPanel(appt.id, 'reschedule')}
                      >
                        Reschedule
                      </button>
                    )}
                    {canDecline && (
                      <button
                        type="button"
                        className="btn ghost sm"
                        style={{ borderColor: 'var(--r)', color: 'var(--r)' }}
                        disabled={isBusy}
                        onClick={() => openPanel(appt.id, 'decline')}
                      >
                        Decline
                      </button>
                    )}
                  </div>
                </div>

                {panel === 'decline' && (
                  <div style={{ marginTop: 14, paddingTop: 14, borderTop: '1px solid var(--line)' }}>
                    <label htmlFor={`decline-${appt.id}`}>Reason for declining</label>
                    <textarea
                      id={`decline-${appt.id}`}
                      rows={2}
                      placeholder="e.g. I have a court hearing at that time."
                      value={reasons[appt.id] || ''}
                      onChange={(e) => setReasons((prev) => ({ ...prev, [appt.id]: e.target.value }))}
                    />
                    <div className="row" style={{ justifyContent: 'flex-start', gap: 8, marginTop: 10 }}>
                      <button
                        type="button"
                        className="btn sm"
                        style={{ background: 'var(--r)', borderColor: 'var(--r)' }}
                        disabled={isBusy}
                        onClick={() => handleDecline(appt.id)}
                      >
                        Confirm decline
                      </button>
                      <button
                        type="button"
                        className="btn ghost sm"
                        onClick={() => openPanel(appt.id, null)}
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}

                {panel === 'reschedule' && (
                  <div style={{ marginTop: 14, paddingTop: 14, borderTop: '1px solid var(--line)' }}>
                    <label htmlFor={`reschedule-${appt.id}`}>Choose a free future slot to propose</label>
                    {freeSlots.length === 0 ? (
                      <p style={{ marginTop: 6 }}>
                        You have no free future slots.{' '}
                        <Link to="/lawyer/availability" style={{ color: 'var(--amber)' }}>
                          Add availability slots →
                        </Link>
                      </p>
                    ) : (
                      <>
                        <select
                          id={`reschedule-${appt.id}`}
                          value={selectedSlot[appt.id] || ''}
                          onChange={(e) => setSelectedSlot((prev) => ({ ...prev, [appt.id]: e.target.value }))}
                        >
                          <option value="">— Select a slot —</option>
                          {freeSlots.map((slot) => (
                            <option key={slot.id} value={slot.id}>
                              {formatDhaka(slot.starts_at)} — {formatDhaka(slot.ends_at)}
                            </option>
                          ))}
                        </select>
                        <div className="row" style={{ justifyContent: 'flex-start', gap: 8, marginTop: 10 }}>
                          <button
                            type="button"
                            className="btn sm"
                            disabled={isBusy}
                            onClick={() => handleReschedule(appt.id)}
                          >
                            Send proposal
                          </button>
                          <button
                            type="button"
                            className="btn ghost sm"
                            onClick={() => openPanel(appt.id, null)}
                          >
                            Cancel
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </main>
  );
}
