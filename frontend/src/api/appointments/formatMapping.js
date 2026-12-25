/**
 * Agreed UI <-> Schema mapping for Appointments (SRS 7.7 & docs/api/openapi.yaml).
 *
 * Schema `consultation_format` values: 'video' | 'audio' | 'chat' | 'in_person'
 * UI mode grouping:
 *   - 'online'    -> 'video' | 'audio' | 'chat'
 *   - 'in_person' -> 'in_person'
 */

export const CONSULTATION_MODES = [
  {
    key: 'online',
    label: 'Online',
    description: 'Remote consultation via video, audio, or chat',
    formats: ['video', 'audio', 'chat'],
  },
  {
    key: 'in_person',
    label: 'In-Person',
    description: 'Face-to-face meeting at the advocate’s chamber',
    formats: ['in_person'],
  },
];

export const FORMAT_META = {
  video: {
    value: 'video',
    mode: 'online',
    label: 'Video Call',
    modeLabel: 'Online',
    displayLabel: 'Video Call (Online)',
    shortDesc: 'Encrypted HD video room',
  },
  audio: {
    value: 'audio',
    mode: 'online',
    label: 'Audio Call',
    modeLabel: 'Online',
    displayLabel: 'Audio Call (Online)',
    shortDesc: 'Voice-only consultation',
  },
  chat: {
    value: 'chat',
    mode: 'online',
    label: 'Live Chat',
    modeLabel: 'Online',
    displayLabel: 'Live Chat (Online)',
    shortDesc: 'Written legal messaging session',
  },
  in_person: {
    value: 'in_person',
    mode: 'in_person',
    label: 'In-Person Chamber',
    modeLabel: 'In-Person',
    displayLabel: 'In-Person Chamber',
    shortDesc: 'Visit the advocate’s chamber',
  },
};

/** Maps all 15 SRS 7.7 schema states to client badge categories. */
export const STATUS_TO_BADGE = {
  slot_reserved: 'pending',
  payment_pending: 'pending',
  awaiting_lawyer: 'pending',
  rescheduled: 'pending',
  confirmed: 'confirmed',
  in_progress: 'confirmed',
  declined: 'declined',
  cancelled: 'cancelled',
  expired: 'cancelled',
  refunded: 'cancelled',
  completed: 'completed',
  payment_released: 'completed',
  reviewed: 'completed',
  closed: 'completed',
  disputed: 'disputed',
};

export const BADGE_META = {
  pending: { key: 'pending', label: 'Pending', tone: 'pending' },
  confirmed: { key: 'confirmed', label: 'Confirmed', tone: 'confirmed' },
  declined: { key: 'declined', label: 'Declined', tone: 'declined' },
  cancelled: { key: 'cancelled', label: 'Cancelled', tone: 'cancelled' },
  completed: { key: 'completed', label: 'Completed', tone: 'completed' },
  disputed: { key: 'disputed', label: 'Disputed', tone: 'disputed' },
};

export const STATUS_DETAIL_LABELS = {
  slot_reserved: 'Slot Reserved (Pending Payment)',
  payment_pending: 'Payment Pending',
  awaiting_lawyer: 'Awaiting Lawyer Confirmation',
  rescheduled: 'Reschedule Proposed',
  confirmed: 'Confirmed',
  in_progress: 'In Progress',
  completed: 'Completed',
  disputed: 'Under Dispute',
  payment_released: 'Completed & Settled',
  reviewed: 'Reviewed',
  closed: 'Closed',
  cancelled: 'Cancelled',
  declined: 'Declined by Lawyer',
  expired: 'Hold Expired',
  refunded: 'Refunded',
};

export const NON_FINAL_STATUSES = new Set([
  'slot_reserved',
  'payment_pending',
  'awaiting_lawyer',
  'rescheduled',
  'confirmed',
  'in_progress',
]);

export const UPCOMING_STATUSES = new Set([
  'slot_reserved',
  'payment_pending',
  'awaiting_lawyer',
  'rescheduled',
  'confirmed',
  'in_progress',
]);

export function getFormatMeta(format) {
  return FORMAT_META[format] ?? {
    value: format,
    mode: 'online',
    label: format,
    modeLabel: 'Online',
    displayLabel: format,
    shortDesc: '',
  };
}

export function getUiStatusKey(schemaStatus) {
  return STATUS_TO_BADGE[schemaStatus] ?? 'pending';
}

export function getBadgeMeta(schemaStatus) {
  const key = getUiStatusKey(schemaStatus);
  return BADGE_META[key] ?? BADGE_META.pending;
}

export function getDetailedStatusLabel(schemaStatus) {
  return STATUS_DETAIL_LABELS[schemaStatus] ?? schemaStatus;
}

export function isUpcomingAppointment(appointment, now = new Date()) {
  if (!appointment) return false;
  const end = new Date(appointment.scheduled_end);
  return UPCOMING_STATUSES.has(appointment.status) && end >= now;
}

export function canCancelAppointment(appointment, now = new Date()) {
  if (!appointment) return false;
  if (typeof appointment.can_cancel === 'boolean') {
    // Re-check clock on client so buttons disable automatically once start passes.
    return appointment.can_cancel && now < new Date(appointment.scheduled_start);
  }
  return (
    NON_FINAL_STATUSES.has(appointment.status) &&
    now < new Date(appointment.scheduled_start)
  );
}

export function formatFeeBDT(feeAmount) {
  const numeric = Number(feeAmount ?? 0);
  if (!Number.isFinite(numeric) || numeric <= 0) return 'Free';
  return `৳${numeric.toLocaleString('en-BD', { maximumFractionDigits: 0 })}`;
}
