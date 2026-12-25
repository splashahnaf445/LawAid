import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  createMySlot,
  createWeeklySlots,
  deleteMySlot,
  extractApiError,
  listMySlots,
} from '../../api/slots';
import { useAuth } from '../../auth/AuthContext';

const FORMAT_OPTIONS = [
  { value: 'video', label: 'Video' },
  { value: 'audio', label: 'Audio' },
  { value: 'chat', label: 'Chat' },
  { value: 'in_person', label: 'In person' },
];

// Python weekday numbering (0=Monday .. 6=Sunday) matches backend WeeklySlotPatternSerializer.
const WEEKDAYS = [
  { value: 0, label: 'Mon' },
  { value: 1, label: 'Tue' },
  { value: 2, label: 'Wed' },
  { value: 3, label: 'Thu' },
  { value: 4, label: 'Fri' },
  { value: 5, label: 'Sat' },
  { value: 6, label: 'Sun' },
];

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

function toDhakaDateInput(offsetDays = 1) {
  const d = new Date(Date.now() + offsetDays * 86400000);
  // Format YYYY-MM-DD in Asia/Dhaka
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Dhaka',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(d);
  const map = Object.fromEntries(parts.map((p) => [p.type, p.value]));
  return `${map.year}-${map.month}-${map.day}`;
}

function toDhakaIsoFromInput(localValue) {
  // datetime-local gives "YYYY-MM-DDTHH:mm"; attach Asia/Dhaka offset explicitly.
  if (!localValue) return '';
  return localValue.length === 16 ? `${localValue}:00+06:00` : `${localValue}+06:00`;
}

export default function LawyerAvailability() {
  const { user } = useAuth();
  const isVerified = user?.verification_status === 'approved';

  const [slots, setSlots] = useState([]);
  const [loading, setLoading] = useState(true);
  const [mode, setMode] = useState('single'); // 'single' | 'weekly'
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [deletingId, setDeletingId] = useState(null);

  // Single slot state
  const defaultDate = toDhakaDateInput(1);
  const [startsAt, setStartsAt] = useState(`${defaultDate}T16:00`);
  const [endsAt, setEndsAt] = useState(`${defaultDate}T16:30`);
  const [singleFormats, setSingleFormats] = useState(['video', 'audio', 'chat']);

  // Weekly pattern state
  const [weekdays, setWeekdays] = useState([0, 2]);
  const [startTime, setStartTime] = useState('16:00');
  const [endTime, setEndTime] = useState('18:00');
  const [slotMinutes, setSlotMinutes] = useState(30);
  const [fromDate, setFromDate] = useState(toDhakaDateInput(1));
  const [toDate, setToDate] = useState(toDhakaDateInput(14));
  const [weeklyFormats, setWeeklyFormats] = useState(['video', 'audio', 'chat']);

  const loadSlots = useCallback(async () => {
    setLoading(true);
    try {
      const data = await listMySlots();
      setSlots(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(extractApiError(err, 'Could not load your availability slots.'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSlots();
  }, [loadSlots]);

  function toggleValue(list, setter, value) {
    setter(list.includes(value) ? list.filter((v) => v !== value) : [...list, value]);
  }

  async function handleSingleSubmit(e) {
    e.preventDefault();
    setError('');
    setSuccess('');

    if (!singleFormats.length) {
      setError('Select at least one consultation format.');
      return;
    }

    setSubmitting(true);
    try {
      await createMySlot({
        starts_at: toDhakaIsoFromInput(startsAt),
        ends_at: toDhakaIsoFromInput(endsAt),
        formats: singleFormats,
      });
      setSuccess('Availability slot added.');
      await loadSlots();
    } catch (err) {
      setError(extractApiError(err, 'Failed to create slot.'));
    } finally {
      setSubmitting(false);
    }
  }

  async function handleWeeklySubmit(e) {
    e.preventDefault();
    setError('');
    setSuccess('');

    if (!weekdays.length) {
      setError('Select at least one weekday.');
      return;
    }
    if (!weeklyFormats.length) {
      setError('Select at least one consultation format.');
      return;
    }

    setSubmitting(true);
    try {
      const res = await createWeeklySlots({
        weekdays,
        start_time: startTime,
        end_time: endTime,
        slot_minutes: Number(slotMinutes),
        from_date: fromDate,
        to_date: toDate,
        formats: weeklyFormats,
      });
      setSuccess(`Created ${res.count} availability slot${res.count === 1 ? '' : 's'}.`);
      await loadSlots();
    } catch (err) {
      setError(extractApiError(err, 'Failed to create weekly slots.'));
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete(slotId) {
    setError('');
    setSuccess('');
    setDeletingId(slotId);
    try {
      await deleteMySlot(slotId);
      setSlots((prev) => prev.filter((s) => s.id !== slotId));
      setSuccess('Slot removed.');
    } catch (err) {
      setError(extractApiError(err, 'Could not delete slot.'));
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <main className="portal">
      <div className="row" style={{ marginBottom: 20 }}>
        <div>
          <h1 style={{ margin: 0 }}>Availability &amp; Slots</h1>
          <p style={{ marginTop: 6 }}>
            Manage your open consultation times (all times shown in Asia/Dhaka, GMT+6).
          </p>
        </div>
        <Link className="btn ghost sm" to="/lawyer/dashboard">← Back to Dashboard</Link>
      </div>

      {!isVerified && (
        <div
          className="portal-card"
          style={{ borderColor: 'var(--amber)', marginBottom: 20, fontWeight: 400 }}
        >
          <span className="pill" style={{ marginRight: 8 }}>Verification pending</span>
          Only verified lawyers can create new availability slots.
        </div>
      )}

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

      <section className="portal-card" style={{ marginBottom: 28, fontWeight: 400 }}>
        <div className="row" style={{ marginBottom: 18, justifyContent: 'flex-start' }}>
          <button
            type="button"
            className={`btn sm ${mode === 'single' ? '' : 'ghost'}`}
            onClick={() => { setMode('single'); setError(''); setSuccess(''); }}
          >
            Add single slot
          </button>
          <button
            type="button"
            className={`btn sm ${mode === 'weekly' ? '' : 'ghost'}`}
            onClick={() => { setMode('weekly'); setError(''); setSuccess(''); }}
          >
            Add weekly pattern
          </button>
        </div>

        {mode === 'single' ? (
          <form onSubmit={handleSingleSubmit} className="grid">
            <div className="grid g2">
              <div>
                <label htmlFor="slot-start">Start (Asia/Dhaka)</label>
                <input
                  id="slot-start"
                  type="datetime-local"
                  value={startsAt}
                  onChange={(e) => setStartsAt(e.target.value)}
                  required
                />
              </div>
              <div>
                <label htmlFor="slot-end">End (Asia/Dhaka)</label>
                <input
                  id="slot-end"
                  type="datetime-local"
                  value={endsAt}
                  onChange={(e) => setEndsAt(e.target.value)}
                  required
                />
              </div>
            </div>

            <div>
              <label>Consultation formats</label>
              <div className="row" style={{ justifyContent: 'flex-start' }}>
                {FORMAT_OPTIONS.map((opt) => {
                  const active = singleFormats.includes(opt.value);
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      className={`opt ${active ? 'on' : ''}`}
                      style={{ cursor: 'pointer', color: 'var(--tx)', background: active ? '#f59e0b18' : '#0b1c38' }}
                      onClick={() => toggleValue(singleFormats, setSingleFormats, opt.value)}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
            </div>

            <div>
              <button className="btn" type="submit" disabled={submitting}>
                {submitting ? 'Saving...' : 'Create slot'}
              </button>
            </div>
          </form>
        ) : (
          <form onSubmit={handleWeeklySubmit} className="grid">
            <div>
              <label>Weekdays</label>
              <div className="row" style={{ justifyContent: 'flex-start', gap: 8 }}>
                {WEEKDAYS.map((day) => {
                  const active = weekdays.includes(day.value);
                  return (
                    <button
                      key={day.value}
                      type="button"
                      className={`opt ${active ? 'on' : ''}`}
                      style={{ cursor: 'pointer', minWidth: 56, color: 'var(--tx)', background: active ? '#f59e0b18' : '#0b1c38' }}
                      onClick={() => toggleValue(weekdays, setWeekdays, day.value)}
                    >
                      {day.label}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="grid g2">
              <div>
                <label htmlFor="weekly-start-time">Start time (Asia/Dhaka)</label>
                <input
                  id="weekly-start-time"
                  type="time"
                  value={startTime}
                  onChange={(e) => setStartTime(e.target.value)}
                  required
                />
              </div>
              <div>
                <label htmlFor="weekly-end-time">End time (Asia/Dhaka)</label>
                <input
                  id="weekly-end-time"
                  type="time"
                  value={endTime}
                  onChange={(e) => setEndTime(e.target.value)}
                  required
                />
              </div>
            </div>

            <div className="grid g2">
              <div>
                <label htmlFor="weekly-from-date">From date</label>
                <input
                  id="weekly-from-date"
                  type="date"
                  value={fromDate}
                  onChange={(e) => setFromDate(e.target.value)}
                  required
                />
              </div>
              <div>
                <label htmlFor="weekly-to-date">To date</label>
                <input
                  id="weekly-to-date"
                  type="date"
                  value={toDate}
                  onChange={(e) => setToDate(e.target.value)}
                  required
                />
              </div>
            </div>

            <div>
              <label htmlFor="weekly-slot-minutes">Slot duration (minutes)</label>
              <input
                id="weekly-slot-minutes"
                type="number"
                min={10}
                max={240}
                step={5}
                value={slotMinutes}
                onChange={(e) => setSlotMinutes(e.target.value)}
                required
              />
            </div>

            <div>
              <label>Consultation formats</label>
              <div className="row" style={{ justifyContent: 'flex-start' }}>
                {FORMAT_OPTIONS.map((opt) => {
                  const active = weeklyFormats.includes(opt.value);
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      className={`opt ${active ? 'on' : ''}`}
                      style={{ cursor: 'pointer', color: 'var(--tx)', background: active ? '#f59e0b18' : '#0b1c38' }}
                      onClick={() => toggleValue(weeklyFormats, setWeeklyFormats, opt.value)}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
            </div>

            <div>
              <button className="btn" type="submit" disabled={submitting}>
                {submitting ? 'Generating...' : 'Generate weekly slots'}
              </button>
            </div>
          </form>
        )}
      </section>

      <section>
        <div className="row" style={{ marginBottom: 12 }}>
          <h2 style={{ margin: 0, fontSize: 18 }}>Your slots ({slots.length})</h2>
          <button className="btn ghost sm" type="button" onClick={loadSlots} disabled={loading}>
            Refresh
          </button>
        </div>

        {loading ? (
          <p>Loading slots...</p>
        ) : slots.length === 0 ? (
          <div className="portal-card" style={{ fontWeight: 400, color: 'var(--mut)' }}>
            No availability slots yet. Add a single slot or generate a weekly pattern above.
          </div>
        ) : (
          <div className="grid">
            {slots.map((slot) => (
              <div key={slot.id} className="portal-card row" style={{ fontWeight: 400 }}>
                <div>
                  <div style={{ fontWeight: 600 }}>
                    {formatDhaka(slot.starts_at)} — {formatDhaka(slot.ends_at)}
                  </div>
                  <div style={{ marginTop: 6, display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                    <span className={`pill ${slot.is_booked ? 'r' : 'g'}`}>
                      {slot.is_booked ? 'Booked' : 'Free'}
                    </span>
                    {slot.formats?.map((f) => (
                      <span key={f} className="pill">{f.replace('_', ' ')}</span>
                    ))}
                  </div>
                </div>

                {!slot.is_booked && (
                  <button
                    type="button"
                    className="btn ghost sm"
                    style={{ borderColor: 'var(--r)', color: 'var(--r)' }}
                    disabled={deletingId === slot.id}
                    onClick={() => handleDelete(slot.id)}
                  >
                    {deletingId === slot.id ? 'Deleting...' : 'Delete'}
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </section>
    </main>
  );
}
