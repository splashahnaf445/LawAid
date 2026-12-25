/**
 * Stateful mock data for `/client/appointments` development & preview.
 * Mirrors docs/api/openapi.yaml schemas and db/seed.sql Bangladesh advocates.
 * Enforces the exact same invariants as the backend service:
 *   - No double booking of a slot (throws 409)
 *   - Cancel only before scheduled_start (throws 409)
 *   - Releases slot on cancel so it can be re-booked
 */
import { canCancelAppointment, getFormatMeta, getUiStatusKey } from './formatMapping';

const addHours = (hours) => new Date(Date.now() + hours * 3600 * 1000).toISOString();
const addDaysAt = (days, hour, minute = 0) => {
  const d = new Date();
  d.setDate(d.getDate() + days);
  d.setHours(hour, minute, 0, 0);
  return d.toISOString();
};
const plusMinutes = (iso, mins) => new Date(new Date(iso).getTime() + mins * 60000).toISOString();

export const MOCK_LAWYERS = [
  {
    lawyer_id: 'a0000000-0000-7000-8000-000000000011',
    full_name: 'Rafiqul Islam',
    honorific: 'Barrister',
    headline: 'Senior Advocate, Supreme Court of Bangladesh',
    bar_council_no: 'SC-7841',
    bar_association: 'Supreme Court Bar Association',
    district: 'Dhaka',
    specialization: 'Civil & Property, Constitutional / Writ',
    chamber_address: 'Room 402, Supreme Court Bar Annex, Dhaka',
    consultation_fee: '1500.00',
    years_experience: 18,
    is_verified: true,
    avatar_url: null,
  },
  {
    lawyer_id: 'a0000000-0000-7000-8000-000000000012',
    full_name: 'Nusrat Adil',
    honorific: 'Adv.',
    headline: 'Advocate, Dhaka District & Sessions Court',
    bar_council_no: 'DH-10492',
    bar_association: 'Dhaka Bar Association',
    district: 'Dhaka',
    specialization: 'Family & Custody, Cyber Law',
    chamber_address: 'Suite 12, Court House Street, Kotwali, Dhaka',
    consultation_fee: '800.00',
    years_experience: 11,
    is_verified: true,
    avatar_url: null,
  },
  {
    lawyer_id: 'a0000000-0000-7000-8000-000000000015',
    full_name: 'Tahmid Hasan',
    honorific: 'Adv.',
    headline: 'Advocate, High Court Division',
    bar_council_no: 'SC-5120',
    bar_association: 'Supreme Court Bar Association',
    district: 'Dhaka',
    specialization: 'Labor Law, Corporate & Commercial',
    chamber_address: 'Level 5, Bijoy Nagar Tower, Dhaka',
    consultation_fee: '0.00',
    years_experience: 9,
    is_verified: true,
    avatar_url: null,
  },
];

function createMockSlots() {
  const slots = [];
  let idx = 1;
  for (const lawyer of MOCK_LAWYERS) {
    for (let day = 1; day <= 4; day += 1) {
      for (const hour of [10, 15]) {
        const startsAt = addDaysAt(day, hour, 0);
        slots.push({
          id: `b0000000-0000-7000-8000-${String(idx).padStart(12, '0')}`,
          lawyer_id: lawyer.lawyer_id,
          starts_at: startsAt,
          ends_at: plusMinutes(startsAt, 45),
          formats:
            lawyer.lawyer_id === 'a0000000-0000-7000-8000-000000000015'
              ? ['video', 'audio', 'chat']
              : ['video', 'audio', 'chat', 'in_person'],
          is_booked: false,
        });
        idx += 1;
      }
    }
  }
  return slots;
}

const mockSlots = createMockSlots();
// Reserve slot 1 for an existing confirmed mock appointment.
mockSlots[0].is_booked = true;
// Reserve slot 9 for an existing pending mock appointment.
mockSlots[8].is_booked = true;

const mockAppointments = [
  {
    id: 'c0000000-0000-7000-8000-000000000001',
    client_id: 'a0000000-0000-7000-8000-000000000021',
    lawyer_id: MOCK_LAWYERS[0].lawyer_id,
    slot_id: mockSlots[0].id,
    proposed_slot_id: null,
    case_id: null,
    practice_area_id: 4,
    format: 'video',
    status: 'confirmed',
    scheduled_start: mockSlots[0].starts_at,
    scheduled_end: mockSlots[0].ends_at,
    issue_summary: 'Illegal eviction notice from developer; need injunction advice.',
    fee_amount: '1500.00',
    is_free: false,
    is_sos: false,
    ai_recommended: true,
    hold_expires_at: null,
    cancelled_by: null,
    cancel_reason: null,
    created_at: addHours(-12),
    updated_at: addHours(-6),
    lawyer_name: MOCK_LAWYERS[0].full_name,
    lawyer_honorific: MOCK_LAWYERS[0].honorific,
    lawyer_headline: MOCK_LAWYERS[0].headline,
    lawyer_bar_council_no: MOCK_LAWYERS[0].bar_council_no,
    lawyer_district: MOCK_LAWYERS[0].district,
    lawyer_chamber_address: MOCK_LAWYERS[0].chamber_address,
    lawyer_avatar_url: null,
    client_name: 'Demo Client',
    practice_area_name: 'Civil & Property',
  },
  {
    id: 'c0000000-0000-7000-8000-000000000002',
    client_id: 'a0000000-0000-7000-8000-000000000021',
    lawyer_id: MOCK_LAWYERS[1].lawyer_id,
    slot_id: mockSlots[8].id,
    proposed_slot_id: null,
    case_id: null,
    practice_area_id: 5,
    format: 'in_person',
    status: 'awaiting_lawyer',
    scheduled_start: mockSlots[8].starts_at,
    scheduled_end: mockSlots[8].ends_at,
    issue_summary: 'Custody arrangement consultation and required family court filings.',
    fee_amount: '800.00',
    is_free: false,
    is_sos: false,
    ai_recommended: false,
    hold_expires_at: null,
    cancelled_by: null,
    cancel_reason: null,
    created_at: addHours(-2),
    updated_at: addHours(-2),
    lawyer_name: MOCK_LAWYERS[1].full_name,
    lawyer_honorific: MOCK_LAWYERS[1].honorific,
    lawyer_headline: MOCK_LAWYERS[1].headline,
    lawyer_bar_council_no: MOCK_LAWYERS[1].bar_council_no,
    lawyer_district: MOCK_LAWYERS[1].district,
    lawyer_chamber_address: MOCK_LAWYERS[1].chamber_address,
    lawyer_avatar_url: null,
    client_name: 'Demo Client',
    practice_area_name: 'Family & Custody',
  },
  {
    id: 'c0000000-0000-7000-8000-000000000003',
    client_id: 'a0000000-0000-7000-8000-000000000021',
    lawyer_id: MOCK_LAWYERS[0].lawyer_id,
    slot_id: null,
    proposed_slot_id: null,
    case_id: null,
    practice_area_id: 9,
    format: 'audio',
    status: 'completed',
    scheduled_start: addDaysAt(-4, 11, 0),
    scheduled_end: addDaysAt(-4, 11, 45),
    issue_summary: 'Inheritance share review for ancestral land in Gazipur.',
    fee_amount: '1500.00',
    is_free: false,
    is_sos: false,
    ai_recommended: false,
    hold_expires_at: null,
    cancelled_by: null,
    cancel_reason: null,
    created_at: addDaysAt(-6, 9, 0),
    updated_at: addDaysAt(-4, 12, 0),
    lawyer_name: MOCK_LAWYERS[0].full_name,
    lawyer_honorific: MOCK_LAWYERS[0].honorific,
    lawyer_headline: MOCK_LAWYERS[0].headline,
    lawyer_bar_council_no: MOCK_LAWYERS[0].bar_council_no,
    lawyer_district: MOCK_LAWYERS[0].district,
    lawyer_chamber_address: MOCK_LAWYERS[0].chamber_address,
    lawyer_avatar_url: null,
    client_name: 'Demo Client',
    practice_area_name: 'Inheritance & Probate',
  },
  {
    id: 'c0000000-0000-7000-8000-000000000004',
    client_id: 'a0000000-0000-7000-8000-000000000021',
    lawyer_id: MOCK_LAWYERS[1].lawyer_id,
    slot_id: null,
    proposed_slot_id: null,
    case_id: null,
    practice_area_id: 7,
    format: 'chat',
    status: 'declined',
    scheduled_start: addDaysAt(-2, 16, 0),
    scheduled_end: addDaysAt(-2, 16, 30),
    issue_summary: 'Online harassment complaint guidance under Cyber Security Act.',
    fee_amount: '800.00',
    is_free: false,
    is_sos: false,
    ai_recommended: false,
    hold_expires_at: null,
    cancelled_by: MOCK_LAWYERS[1].lawyer_id,
    cancel_reason: 'Conflicting High Court hearing at that slot.',
    created_at: addDaysAt(-5, 14, 0),
    updated_at: addDaysAt(-3, 10, 0),
    lawyer_name: MOCK_LAWYERS[1].full_name,
    lawyer_honorific: MOCK_LAWYERS[1].honorific,
    lawyer_headline: MOCK_LAWYERS[1].headline,
    lawyer_bar_council_no: MOCK_LAWYERS[1].bar_council_no,
    lawyer_district: MOCK_LAWYERS[1].district,
    lawyer_chamber_address: MOCK_LAWYERS[1].chamber_address,
    lawyer_avatar_url: null,
    client_name: 'Demo Client',
    practice_area_name: 'Cyber Law',
  },
];

const mockHistory = {
  'c0000000-0000-7000-8000-000000000001': [
    { id: 1, appointment_id: 'c0000000-0000-7000-8000-000000000001', from_status: null, to_status: 'slot_reserved', changed_by_name: 'Demo Client', note: 'Slot reserved.', changed_at: addHours(-12) },
    { id: 2, appointment_id: 'c0000000-0000-7000-8000-000000000001', from_status: 'slot_reserved', to_status: 'awaiting_lawyer', changed_by_name: 'Demo Client', note: 'Payment completed.', changed_at: addHours(-11) },
    { id: 3, appointment_id: 'c0000000-0000-7000-8000-000000000001', from_status: 'awaiting_lawyer', to_status: 'confirmed', changed_by_name: 'Rafiqul Islam', note: 'Confirmed by advocate.', changed_at: addHours(-6) },
  ],
  'c0000000-0000-7000-8000-000000000002': [
    { id: 4, appointment_id: 'c0000000-0000-7000-8000-000000000002', from_status: null, to_status: 'awaiting_lawyer', changed_by_name: 'Demo Client', note: 'Booking submitted.', changed_at: addHours(-2) },
  ],
};

function enrich(appt) {
  const fmtMeta = getFormatMeta(appt.format);
  return {
    ...appt,
    ui_status: getUiStatusKey(appt.status),
    format_mode: fmtMeta.mode,
    format_label: fmtMeta.label,
    can_cancel: canCancelAppointment({ ...appt, can_cancel: undefined }),
  };
}

function makeHttpError(status, detail) {
  const err = new Error(detail);
  err.status = status;
  err.data = { detail };
  return err;
}

export function mockListLawyerSlots(lawyerId) {
  const now = Date.now();
  // Match known mock lawyer; for any unknown real lawyer ID from search, synthesize preview slots.
  const existing = mockSlots.filter((s) => s.lawyer_id === lawyerId);
  if (existing.length > 0) {
    return existing
      .filter((s) => !s.is_booked && new Date(s.starts_at).getTime() > now)
      .sort((a, b) => new Date(a.starts_at) - new Date(b.starts_at));
  }
  const generated = [];
  for (let day = 1; day <= 3; day += 1) {
    for (const hour of [10, 15]) {
      const startsAt = addDaysAt(day, hour, 0);
      const slot = {
        id: `b0000000-0000-7000-9999-${lawyerId.slice(0, 6)}${day}${hour}00`.slice(0, 36),
        lawyer_id: lawyerId,
        starts_at: startsAt,
        ends_at: plusMinutes(startsAt, 45),
        formats: ['video', 'audio', 'chat', 'in_person'],
        is_booked: false,
      };
      mockSlots.push(slot);
      generated.push(slot);
    }
  }
  return generated;
}

export function mockListAppointments({ tab, status } = {}) {
  const now = new Date();
  let items = mockAppointments.map(enrich);

  if (tab === 'upcoming') {
    items = items.filter(
      (a) =>
        ['slot_reserved', 'payment_pending', 'awaiting_lawyer', 'rescheduled', 'confirmed', 'in_progress'].includes(a.status) &&
        new Date(a.scheduled_end) >= now
    );
  } else if (tab === 'past') {
    items = items.filter(
      (a) =>
        !['slot_reserved', 'payment_pending', 'awaiting_lawyer', 'rescheduled', 'confirmed', 'in_progress'].includes(a.status) ||
        new Date(a.scheduled_end) < now
    );
  }

  if (status) {
    items = items.filter((a) => a.status === status || a.ui_status === status);
  }

  items.sort((a, b) => new Date(b.scheduled_start) - new Date(a.scheduled_start));
  return { count: items.length, next: null, previous: null, results: items, __mock: true };
}

export function mockBookAppointment(payload, lawyerHint = null) {
  const slot = mockSlots.find((s) => s.id === payload.slot_id);
  if (!slot) throw makeHttpError(404, 'Availability slot not found.');
  if (slot.is_booked) throw makeHttpError(409, 'This slot is no longer available.');
  if (new Date(slot.starts_at) <= new Date()) {
    throw makeHttpError(409, 'Cannot book a slot that has already started.');
  }
  if (!slot.formats.includes(payload.format)) {
    throw makeHttpError(400, `Format '${payload.format}' is not supported for this slot.`);
  }

  const lawyer =
    MOCK_LAWYERS.find((l) => l.lawyer_id === payload.lawyer_id) ||
    lawyerHint || {
      lawyer_id: payload.lawyer_id,
      full_name: 'Verified Advocate',
      honorific: 'Adv.',
      headline: 'Advocate',
      bar_council_no: 'BAR-0000',
      district: 'Dhaka',
      chamber_address: 'Dhaka',
      consultation_fee: '1000.00',
    };

  const fee = Number(lawyer.consultation_fee ?? 0);
  const initialStatus = fee === 0 ? 'awaiting_lawyer' : 'slot_reserved';
  const nowIso = new Date().toISOString();
  const id = `c0000000-0000-7000-8000-${String(mockAppointments.length + 101).padStart(12, '0')}`;

  slot.is_booked = true;
  const created = {
    id,
    client_id: 'a0000000-0000-7000-8000-000000000021',
    lawyer_id: payload.lawyer_id,
    slot_id: slot.id,
    proposed_slot_id: null,
    case_id: payload.case_id ?? null,
    practice_area_id: payload.practice_area_id ?? null,
    format: payload.format,
    status: initialStatus,
    scheduled_start: slot.starts_at,
    scheduled_end: slot.ends_at,
    issue_summary: (payload.issue_summary || '').trim() || null,
    fee_amount: fee.toFixed(2),
    is_free: fee === 0,
    is_sos: false,
    ai_recommended: false,
    hold_expires_at: fee === 0 ? null : plusMinutes(nowIso, 15),
    cancelled_by: null,
    cancel_reason: null,
    created_at: nowIso,
    updated_at: nowIso,
    lawyer_name: lawyer.full_name,
    lawyer_honorific: lawyer.honorific || 'Adv.',
    lawyer_headline: lawyer.headline || 'Advocate',
    lawyer_bar_council_no: lawyer.bar_council_no || '—',
    lawyer_district: lawyer.district || 'Dhaka',
    lawyer_chamber_address: lawyer.chamber_address || '',
    lawyer_avatar_url: lawyer.avatar_url || null,
    client_name: 'Demo Client',
    practice_area_name: null,
  };

  mockAppointments.unshift(created);
  mockHistory[id] = [
    {
      id: Date.now(),
      appointment_id: id,
      from_status: null,
      to_status: initialStatus,
      changed_by_name: 'Demo Client',
      note: 'Appointment created (mock preview).',
      changed_at: nowIso,
    },
  ];
  return { ...enrich(created), __mock: true };
}

export function mockCancelAppointment(appointmentId, reason) {
  const cleanReason = (reason || '').trim();
  if (cleanReason.length < 5) {
    throw makeHttpError(400, 'Cancellation reason must be at least 5 characters.');
  }
  const idx = mockAppointments.findIndex((a) => a.id === appointmentId);
  if (idx === -1) throw makeHttpError(404, 'Appointment not found.');

  const appt = mockAppointments[idx];
  if (!['slot_reserved', 'payment_pending', 'awaiting_lawyer', 'rescheduled', 'confirmed', 'in_progress'].includes(appt.status)) {
    throw makeHttpError(409, `Cannot cancel an appointment with status '${appt.status}'.`);
  }
  if (new Date() >= new Date(appt.scheduled_start)) {
    throw makeHttpError(409, 'Appointments can only be cancelled before their scheduled start time.');
  }

  const prev = appt.status;
  appt.status = 'cancelled';
  appt.cancelled_by = appt.client_id;
  appt.cancel_reason = cleanReason;
  appt.updated_at = new Date().toISOString();

  if (appt.slot_id) {
    const slot = mockSlots.find((s) => s.id === appt.slot_id);
    if (slot) slot.is_booked = false;
  }

  mockHistory[appointmentId] = [
    ...(mockHistory[appointmentId] || []),
    {
      id: Date.now(),
      appointment_id: appointmentId,
      from_status: prev,
      to_status: 'cancelled',
      changed_by_name: 'Demo Client',
      note: cleanReason,
      changed_at: appt.updated_at,
    },
  ];

  return { ...enrich(appt), __mock: true };
}

export function mockGetHistory(appointmentId) {
  return mockHistory[appointmentId] || [];
}
