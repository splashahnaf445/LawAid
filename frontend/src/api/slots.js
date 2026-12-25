/**
 * Lawyer Availability & Slot Management API (SYS-27 / SRS FR-12).
 * Uses Saker's authenticated axios client (baseURL defaults to /api).
 */
import { api } from './client';

export async function listMySlots() {
  const { data } = await api.get('/v1/lawyers/me/slots/');
  return data;
}

export async function createMySlot(payload) {
  const { data } = await api.post('/v1/lawyers/me/slots/', payload);
  return data;
}

export async function createWeeklySlots(payload) {
  const { data } = await api.post('/v1/lawyers/me/slots/weekly/', payload);
  return data;
}

export async function deleteMySlot(slotId) {
  await api.delete(`/v1/lawyers/me/slots/${slotId}/`);
}

export async function listLawyerOpenSlots(lawyerId, params = {}) {
  const { data } = await api.get(`/v1/lawyers/${lawyerId}/slots/`, { params });
  return data;
}

/**
 * Turn a DRF error response into a clear human-readable message.
 */
export function extractApiError(error, fallback = 'Something went wrong. Please try again.') {
  const data = error?.response?.data;
  if (!data) return error?.message || fallback;
  if (typeof data === 'string') return data;
  if (data.detail) return Array.isArray(data.detail) ? data.detail.join(' ') : String(data.detail);
  if (Array.isArray(data.non_field_errors) && data.non_field_errors.length) {
    return data.non_field_errors.join(' ');
  }
  const parts = [];
  for (const [key, val] of Object.entries(data)) {
    const msg = Array.isArray(val) ? val.join(' ') : String(val);
    parts.push(`${key}: ${msg}`);
  }
  return parts.length ? parts.join(' | ') : fallback;
}
