-- Reference DDL for the Appointments & Availability module.
-- Single source of truth remains: LawAid/db/schema.sql (schema: lawaid).
-- Keep this file synchronized whenever appointment tables/constraints change.

SET search_path = lawaid, public;

-- Enum types (defined in db/schema.sql):
--   consultation_format: ('video', 'audio', 'chat', 'in_person')
--   appointment_status: (
--     'slot_reserved', 'payment_pending', 'awaiting_lawyer', 'rescheduled',
--     'confirmed', 'in_progress', 'completed', 'disputed',
--     'payment_released', 'reviewed', 'closed',
--     'cancelled', 'declined', 'expired', 'refunded'
--   )

-- 1. Lawyer availability slots (no overlapping ranges per lawyer)
CREATE TABLE IF NOT EXISTS lawyer_availability_slots (
  id         uuid PRIMARY KEY DEFAULT uuidv7(),
  lawyer_id  uuid NOT NULL REFERENCES lawyer_profiles(user_id) ON DELETE CASCADE,
  starts_at  timestamptz NOT NULL,
  ends_at    timestamptz NOT NULL,
  formats    consultation_format[] NOT NULL DEFAULT '{video,audio,chat}',
  is_booked  boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (ends_at > starts_at),
  EXCLUDE USING gist (lawyer_id WITH =, tstzrange(starts_at, ends_at) WITH &&)
);
CREATE INDEX IF NOT EXISTS idx_slots_open
  ON lawyer_availability_slots (lawyer_id, starts_at)
  WHERE NOT is_booked;

-- 2. Appointments (partial unique index prevents double-booking any active slot)
CREATE TABLE IF NOT EXISTS appointments (
  id                 uuid PRIMARY KEY DEFAULT uuidv7(),
  client_id          uuid NOT NULL REFERENCES client_profiles(user_id) ON DELETE RESTRICT,
  lawyer_id          uuid NOT NULL REFERENCES lawyer_profiles(user_id) ON DELETE RESTRICT,
  slot_id            uuid REFERENCES lawyer_availability_slots(id) ON DELETE SET NULL,
  proposed_slot_id   uuid REFERENCES lawyer_availability_slots(id) ON DELETE SET NULL,
  case_id            uuid REFERENCES cases(id) ON DELETE SET NULL,
  practice_area_id   integer REFERENCES practice_areas(id),
  format             consultation_format NOT NULL,
  status             appointment_status  NOT NULL DEFAULT 'slot_reserved',
  scheduled_start    timestamptz NOT NULL,
  scheduled_end      timestamptz NOT NULL,
  issue_summary      text,
  fee_amount         numeric(10,2) NOT NULL DEFAULT 0 CHECK (fee_amount >= 0),
  is_free            boolean GENERATED ALWAYS AS (fee_amount = 0) STORED,
  is_sos             boolean NOT NULL DEFAULT false,
  ai_recommended     boolean NOT NULL DEFAULT false,
  hold_expires_at    timestamptz,
  cancelled_by       uuid REFERENCES users(id) ON DELETE SET NULL,
  cancel_reason      text,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  CHECK (scheduled_end > scheduled_start)
);
CREATE INDEX IF NOT EXISTS idx_appt_client ON appointments (client_id, scheduled_start DESC);
CREATE INDEX IF NOT EXISTS idx_appt_lawyer ON appointments (lawyer_id, scheduled_start DESC);
CREATE INDEX IF NOT EXISTS idx_appt_status ON appointments (status);
CREATE INDEX IF NOT EXISTS idx_appt_hold
  ON appointments (hold_expires_at)
  WHERE status IN ('slot_reserved', 'payment_pending');

-- Guarantees a slot can never have two live bookings concurrently.
CREATE UNIQUE INDEX IF NOT EXISTS uq_appt_active_slot
  ON appointments (slot_id)
  WHERE slot_id IS NOT NULL
    AND status NOT IN ('cancelled', 'declined', 'expired', 'refunded');

-- 3. Immutable appointment status audit log (FR-37)
CREATE TABLE IF NOT EXISTS appointment_status_history (
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  appointment_id uuid NOT NULL REFERENCES appointments(id) ON DELETE CASCADE,
  from_status    appointment_status,
  to_status      appointment_status NOT NULL,
  changed_by     uuid REFERENCES users(id) ON DELETE SET NULL,
  note           text,
  changed_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_ash_appt
  ON appointment_status_history (appointment_id, changed_at);

-- Database triggers installed in db/schema.sql:
--   trg_appt_lawyer_approved : rejects bookings for unverified lawyers (FR-3)
--   trg_appt_status_log      : inserts into appointment_status_history using lawaid.user_id
--   trg_appt_slot_sync       : keeps lawyer_availability_slots.is_booked in sync
--   expire_unpaid_holds()    : marks expired slot_reserved/payment_pending rows as expired
