import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  AlertCircle,
  Calendar,
  CheckCircle2,
  Plus,
  RefreshCw,
  Scale,
} from 'lucide-react';
import {
  getMockLawyers,
  getUiStatusKey,
  isUpcomingAppointment,
  listAppointments,
} from '../../../api/appointments';
import { getLawyerDetail } from '../../../api/lawyers';
import AppointmentCard from './AppointmentCard';
import BookingFormModal from './BookingFormModal';
import CancelAppointmentModal from './CancelAppointmentModal';
import './appointments.css';

const STATUS_FILTER_OPTIONS = [
  { key: '', label: 'All' },
  { key: 'pending', label: 'Pending' },
  { key: 'confirmed', label: 'Confirmed' },
  { key: 'completed', label: 'Completed' },
  { key: 'declined', label: 'Declined' },
  { key: 'cancelled', label: 'Cancelled' },
];

export default function AppointmentsPage() {
  const [searchParams, setSearchParams] = useSearchParams();

  const [appointments, setAppointments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [isMock, setIsMock] = useState(false);

  const [activeTab, setActiveTab] = useState('upcoming'); // 'upcoming' | 'past'
  const [statusFilter, setStatusFilter] = useState('');

  const [bookingLawyer, setBookingLawyer] = useState(null);
  const [cancelTarget, setCancelTarget] = useState(null);

  const loadAppointments = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await listAppointments({ pageSize: 50 });
      const items = Array.isArray(res) ? res : res.results || [];
      setAppointments(items);
      setIsMock(Boolean(res.isMock || res.__mock));
    } catch (err) {
      setError(
        err?.data?.detail ||
          err?.message ||
          'Unable to load your appointments. Please try again.'
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAppointments();
  }, [loadAppointments]);

  // Support deep-link from lawyer profiles: /client/appointments?book=<lawyer_id>
  useEffect(() => {
    const bookId = searchParams.get('book');
    if (!bookId) return;

    let cancelled = false;
    (async () => {
      try {
        const detail = await getLawyerDetail(bookId);
        if (!cancelled) setBookingLawyer(detail);
      } catch {
        const mockMatch = getMockLawyers().find((l) => l.lawyer_id === bookId);
        if (!cancelled && mockMatch) setBookingLawyer(mockMatch);
      } finally {
        if (!cancelled) {
          const next = new URLSearchParams(searchParams);
          next.delete('book');
          setSearchParams(next, { replace: true });
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [searchParams, setSearchParams]);

  const upcomingList = useMemo(
    () =>
      appointments
        .filter((a) => isUpcomingAppointment(a))
        .sort((a, b) => new Date(a.scheduled_start) - new Date(b.scheduled_start)),
    [appointments]
  );

  const pastList = useMemo(
    () =>
      appointments
        .filter((a) => !isUpcomingAppointment(a))
        .sort((a, b) => new Date(b.scheduled_start) - new Date(a.scheduled_start)),
    [appointments]
  );

  const pendingCount = useMemo(
    () => appointments.filter((a) => getUiStatusKey(a.status) === 'pending').length,
    [appointments]
  );

  const completedCount = useMemo(
    () => appointments.filter((a) => getUiStatusKey(a.status) === 'completed').length,
    [appointments]
  );

  const visibleAppointments = useMemo(() => {
    const base = activeTab === 'upcoming' ? upcomingList : pastList;
    if (!statusFilter) return base;
    return base.filter((a) => getUiStatusKey(a.status) === statusFilter);
  }, [activeTab, upcomingList, pastList, statusFilter]);

  const handleBooked = (created, usedMock) => {
    setBookingLawyer(null);
    setActiveTab('upcoming');
    setStatusFilter('');
    setAppointments((prev) => [created, ...prev.filter((a) => a.id !== created.id)]);
    if (usedMock) setIsMock(true);
    setNotice(
      `Consultation booked with ${created.lawyer_name || 'your advocate'}. It is now listed as pending.`
    );
  };

  const handleCancelled = (updated, usedMock) => {
    setCancelTarget(null);
    setAppointments((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
    if (usedMock) setIsMock(true);
    setNotice('Appointment cancelled successfully. The slot has been released.');
  };

  return (
    <main className="appts-page">
      <div className="appts-header">
        <div>
          <div className="appts-eyebrow">
            <Scale size={14} />
            <span>Client Portal</span>
          </div>
          <h1>Appointments</h1>
          <p className="appts-subtitle">
            Track upcoming and past consultations, check live status updates, or cancel before your scheduled start time.
          </p>
        </div>

        <div className="appts-header-actions">
          <button type="button" className="appts-btn ghost" onClick={loadAppointments} disabled={loading}>
            <RefreshCw size={15} />
            <span>Refresh</span>
          </button>
          <Link to="/lawyers" className="appts-btn">
            <Plus size={16} />
            <span>Book with a Lawyer</span>
          </Link>
        </div>
      </div>

      {isMock && (
        <div className="appts-banner">
          <div className="appts-banner-left">
            <AlertCircle size={16} />
            <span>
              <strong>Mock Preview Mode:</strong> Showing sample appointments because the backend API (<code>/api/v1/appointments/</code>) is offline. Double-booking and cancel-before-start rules still run locally.
            </span>
          </div>
          <button type="button" className="appts-btn ghost sm" onClick={loadAppointments}>
            Retry Live API
          </button>
        </div>
      )}

      {notice && (
        <div className="appts-alert success">
          <CheckCircle2 size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <span style={{ flex: 1 }}>{notice}</span>
          <button
            type="button"
            className="appts-modal-close"
            style={{ width: 24, height: 24 }}
            onClick={() => setNotice('')}
            aria-label="Dismiss"
          >
            ×
          </button>
        </div>
      )}

      {error && (
        <div className="appts-alert error">
          <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>{error}</span>
        </div>
      )}

      {/* Quick stats */}
      <div className="appts-stats">
        <div className="appts-stat-card">
          <div className="appts-stat-label">Upcoming</div>
          <div className="appts-stat-value">{upcomingList.length}</div>
        </div>
        <div className="appts-stat-card">
          <div className="appts-stat-label">Pending Approval</div>
          <div className="appts-stat-value amber">{pendingCount}</div>
        </div>
        <div className="appts-stat-card">
          <div className="appts-stat-label">Completed</div>
          <div className="appts-stat-value ok">{completedCount}</div>
        </div>
        <div className="appts-stat-card">
          <div className="appts-stat-label">Past / Closed</div>
          <div className="appts-stat-value">{pastList.length}</div>
        </div>
      </div>

      {/* Upcoming / Past Tabs + Status filters */}
      <div className="appts-toolbar">
        <div className="appts-tabs" role="tablist" aria-label="Appointment tabs">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'upcoming'}
            className={`appts-tab ${activeTab === 'upcoming' ? 'active' : ''}`}
            onClick={() => setActiveTab('upcoming')}
          >
            <span>Upcoming</span>
            <span className="appts-tab-count">{upcomingList.length}</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'past'}
            className={`appts-tab ${activeTab === 'past' ? 'active' : ''}`}
            onClick={() => setActiveTab('past')}
          >
            <span>Past</span>
            <span className="appts-tab-count">{pastList.length}</span>
          </button>
        </div>

        <div className="appts-filters">
          {STATUS_FILTER_OPTIONS.map((opt) => (
            <button
              key={opt.key || 'all'}
              type="button"
              className={`appts-filter-chip ${statusFilter === opt.key ? 'active' : ''}`}
              onClick={() => setStatusFilter(opt.key)}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {/* List content */}
      {loading ? (
        <div className="appts-empty">
          <Calendar size={32} color="var(--amber)" />
          <h3>Loading your appointments...</h3>
          <p>Fetching your consultations and live status updates.</p>
        </div>
      ) : visibleAppointments.length === 0 ? (
        <div className="appts-empty">
          <Calendar size={36} color="var(--mut)" />
          <h3>
            {statusFilter
              ? `No ${statusFilter} appointments in ${activeTab}`
              : activeTab === 'upcoming'
              ? 'No upcoming appointments'
              : 'No past appointments yet'}
          </h3>
          <p>
            {activeTab === 'upcoming'
              ? 'Browse verified advocates and reserve an open consultation slot.'
              : 'Completed, declined, and cancelled consultations will appear here.'}
          </p>
          {statusFilter ? (
            <button type="button" className="appts-btn ghost" onClick={() => setStatusFilter('')}>
              Clear status filter
            </button>
          ) : (
            <div style={{ display: 'flex', justifyContent: 'center', gap: 10, flexWrap: 'wrap' }}>
              <Link to="/lawyers" className="appts-btn">
                Find a Verified Lawyer
              </Link>
              {isMock && (
                <button
                  type="button"
                  className="appts-btn ghost"
                  onClick={() => setBookingLawyer(getMockLawyers()[0])}
                >
                  Try Demo Booking
                </button>
              )}
            </div>
          )}
        </div>
      ) : (
        <div className="appts-list">
          {visibleAppointments.map((appointment) => (
            <AppointmentCard
              key={appointment.id}
              appointment={appointment}
              onRequestCancel={(target) => setCancelTarget(target)}
            />
          ))}
        </div>
      )}

      {bookingLawyer && (
        <BookingFormModal
          lawyer={bookingLawyer}
          onClose={() => setBookingLawyer(null)}
          onBooked={handleBooked}
        />
      )}

      {cancelTarget && (
        <CancelAppointmentModal
          appointment={cancelTarget}
          onClose={() => setCancelTarget(null)}
          onCancelled={handleCancelled}
        />
      )}
    </main>
  );
}
