/**
 * Barrel exports for the Appointments API folder.
 * All appointments API calls, mock data, and schema/UI mappings live here.
 */
export {
  bookAppointment,
  cancelAppointment,
  getAppointment,
  getAppointmentHistory,
  getMockLawyers,
  listAppointments,
  listLawyerOpenSlots,
} from './appointmentsApi';

export {
  BADGE_META,
  CONSULTATION_MODES,
  FORMAT_META,
  NON_FINAL_STATUSES,
  STATUS_DETAIL_LABELS,
  STATUS_TO_BADGE,
  UPCOMING_STATUSES,
  canCancelAppointment,
  formatFeeBDT,
  getBadgeMeta,
  getDetailedStatusLabel,
  getFormatMeta,
  getUiStatusKey,
  isUpcomingAppointment,
} from './formatMapping';
