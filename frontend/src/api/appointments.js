/**
 * Lawyer Booking Actions API (SYS-29 / SRS FR-13).
 * Uses Saker's authenticated axios client (baseURL defaults to /api).
 */
import { api } from './client';

export async function listMyLawyerAppointments(params = {}) {
  const { data } = await api.get('/v1/lawyers/me/appointments/', { params });
  return data;
}

export async function acceptAppointment(appointmentId) {
  const { data } = await api.post(`/v1/appointments/${appointmentId}/accept/`);
  return data;
}

export async function declineAppointment(appointmentId, reason) {
  const { data } = await api.post(`/v1/appointments/${appointmentId}/decline/`, { reason });
  return data;
}

export async function rescheduleAppointment(appointmentId, proposedSlotId) {
  const { data } = await api.post(`/v1/appointments/${appointmentId}/reschedule/`, {
    proposed_slot_id: proposedSlotId,
  });
  return data;
}
