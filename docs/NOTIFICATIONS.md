# Notifications (SYS-80, SYS-53, SYS-94)

- API (login required, own rows only): `GET /api/v1/notifications/`, `GET .../unread-count/`, `POST .../{id}/read/`, `POST .../read-all/`
- Raise a reminder from appointments / cases / payments code:
  `schedule_reminder(user=u, key="appointment_reminder", event_at=start, context={"lawyer": name, "time": text})`
  Keys: `appointment_reminder` {lawyer,time}, `hearing_reminder` {case_no,time}, `payment_reminder` {amount,time}
- Delivery: run `python manage.py send_notifications` every minute (cron / Task Scheduler).
- SMS and push only log to the console (no gateway yet). See `backend/notifications/providers.py`.
- Existing database: run `db/patch_notifications.sql` once.
- Not done: reminders are not triggered automatically (appointments, cases and payments are not on main yet).
  Rescheduled or cancelled events do not remove queued reminders.
