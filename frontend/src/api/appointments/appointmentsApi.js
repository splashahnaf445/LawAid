/**
 * Appointments & Availability API client.
 *
 * Uses versioned prefix `/api/v1` (configurable via VITE_API_PREFIX).
 * Supports mock mode when:
 *   - VITE_USE_MOCK_APPOINTMENTS=true, OR
 *   - the live backend is unreachable (network / proxy 502-504 error) and
 *     VITE_USE_MOCK_APPOINTMENTS is not explicitly set to 'false'.
 *
 * Real API errors (400, 401, 403, 404, 409) are ALWAYS surfaced verbatim and
 * never swallowed by mock fallback.
 */
import { apiFetch } from '../http';
import {
  MOCK_LAWYERS,
  mockBookAppointment,
  mockCancelAppointment,
  mockGetHistory,
  mockListAppointments,
  mockListLawyerSlots,
} from './mockAppointmentsData';

const API_PREFIX = (import.meta.env.VITE_API_PREFIX || '/api/v1').replace(/\/$/, '');
const FORCE_MOCK = import.meta.env.VITE_USE_MOCK_APPOINTMENTS === 'true';
const ALLOW_MOCK_FALLBACK = import.meta.env.VITE_USE_MOCK_APPOINTMENTS !== 'false';

function isNetworkUnavailable(err) {
  if (!err) return false;
  if (!err.status) return true; // fetch TypeError / connection refused
  return [502, 503, 504].includes(err.status);
}

/**
 * GET /api/v1/lawyers/{lawyer_id}/slots/
 * Returns unbooked future slots earliest first.
 */
export async function listLawyerOpenSlots(lawyerId, params = {}) {
  if (FORCE_MOCK) {
    return { slots: mockListLawyerSlots(lawyerId), isMock: true };
  }
  const qs = new URLSearchParams();
  if (params.from) qs.append('from', params.from);
  if (params.to) qs.append('to', params.to);
  const query = qs.toString() ? `?${qs.toString()}` : '';

  try {
    const data = await apiFetch(`${API_PREFIX}/lawyers/${lawyerId}/slots/${query}`);
    return { slots: Array.isArray(data) ? data : data.results || [], isMock: false };
  } catch (err) {
    if (ALLOW_MOCK_FALLBACK && isNetworkUnavailable(err)) {
      return { slots: mockListLawyerSlots(lawyerId), isMock: true };
    }
    throw err;
  }
}

/**
 * GET /api/v1/appointments/
 * Returns paginated appointments belonging to the current client.
 */
export async function listAppointments({ tab, status, page, pageSize = 20 } = {}) {
  if (FORCE_MOCK) {
    return { ...mockListAppointments({ tab, status }), isMock: true };
  }
  const qs = new URLSearchParams();
  if (tab) qs.append('tab', tab);
  if (status) qs.append('status', status);
  if (page) qs.append('page', String(page));
  if (pageSize) qs.append('page_size', String(pageSize));
  const query = qs.toString() ? `?${qs.toString()}` : '';

  try {
    const data = await apiFetch(`${API_PREFIX}/appointments/${query}`);
    return { ...data, isMock: false };
  } catch (err) {
    if (ALLOW_MOCK_FALLBACK && isNetworkUnavailable(err)) {
      return { ...mockListAppointments({ tab, status }), isMock: true };
    }
    throw err;
  }
}

/**
 * GET /api/v1/appointments/{appointment_id}/
 */
export async function getAppointment(appointmentId) {
  return await apiFetch(`${API_PREFIX}/appointments/${appointmentId}/`);
}

/**
 * POST /api/v1/appointments/
 * Payload: { lawyer_id, slot_id, format ('video'|'audio'|'chat'|'in_person'), issue_summary }
 */
export async function bookAppointment(payload, lawyerHint = null) {
  if (FORCE_MOCK) {
    return { appointment: mockBookAppointment(payload, lawyerHint), isMock: true };
  }
  try {
    const appointment = await apiFetch(`${API_PREFIX}/appointments/`, {
      method: 'POST',
      body: payload,
    });
    return { appointment, isMock: false };
  } catch (err) {
    if (ALLOW_MOCK_FALLBACK && isNetworkUnavailable(err)) {
      return { appointment: mockBookAppointment(payload, lawyerHint), isMock: true };
    }
    throw err;
  }
}

/**
 * POST /api/v1/appointments/{appointment_id}/cancel/
 * Only succeeds strictly before scheduled_start with reason >= 5 characters.
 */
export async function cancelAppointment(appointmentId, reason) {
  if (FORCE_MOCK) {
    return { appointment: mockCancelAppointment(appointmentId, reason), isMock: true };
  }
  try {
    const appointment = await apiFetch(`${API_PREFIX}/appointments/${appointmentId}/cancel/`, {
      method: 'POST',
      body: { reason },
    });
    return { appointment, isMock: false };
  } catch (err) {
    if (ALLOW_MOCK_FALLBACK && isNetworkUnavailable(err)) {
      return { appointment: mockCancelAppointment(appointmentId, reason), isMock: true };
    }
    throw err;
  }
}

/**
 * GET /api/v1/appointments/{appointment_id}/history/
 */
export async function getAppointmentHistory(appointmentId) {
  if (FORCE_MOCK) {
    return mockGetHistory(appointmentId);
  }
  try {
    return await apiFetch(`${API_PREFIX}/appointments/${appointmentId}/history/`);
  } catch (err) {
    if (ALLOW_MOCK_FALLBACK && isNetworkUnavailable(err)) {
      return mockGetHistory(appointmentId);
    }
    throw err;
  }
}

export function getMockLawyers() {
  return MOCK_LAWYERS;
}
