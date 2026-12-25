-- Run once on a database created before notification_templates (safe to repeat).
SET search_path = lawaid, public;
CREATE TABLE IF NOT EXISTS notification_templates (
  id             uuid PRIMARY KEY DEFAULT uuidv7(),
  key            text NOT NULL,
  channel        notif_channel NOT NULL,
  title_template text NOT NULL,
  body_template  text NOT NULL,
  is_active      boolean NOT NULL DEFAULT true,
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (key, channel)
);

-- Default notification templates (in-app + SMS + push)
INSERT INTO notification_templates (key, channel, title_template, body_template)
SELECT k, c::notif_channel, t, b FROM (VALUES
  ('appointment_reminder', 'Upcoming appointment', 'Your consultation with {lawyer} is at {time}.'),
  ('hearing_reminder',     'Upcoming court hearing', 'Hearing for case {case_no} is at {time}.'),
  ('payment_reminder',     'Payment due', 'BDT {amount} is due by {time}.')
) v(k, t, b) CROSS JOIN unnest(ARRAY['in_app','sms','push']) c
ON CONFLICT (key, channel) DO NOTHING;
