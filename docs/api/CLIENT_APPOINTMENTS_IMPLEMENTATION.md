# Client Appointments Implementation (`/client/appointments`)

This document describes the folder architecture, OpenAPI contract alignment, UI-to-schema mapping, SYS-28 boundary, and verification steps for the **Client Appointments** page.

## Separate Folder Architecture

Each layer is isolated in its own dedicated folder named for its responsibility:

### Backend (`LawAid/backend/appointments/`)
| Folder | Responsibility | Key Files |
| --- | --- | --- |
| `db/` | Database models (1:1 with `db/schema.sql`), reference DDL, constraints, and seed helper | `models.py`, `appointments_schema.sql`, `seed_slots.py` |
| `services/` | Pages backend / **SYS-28** shared booking logic, state machine, guards, domain exceptions | `booking_service.py`, `state_machine.py`, `exceptions.py` |
| `api/` | All REST API code (permissions, serializers, views, URL routes) | `permissions.py`, `serializers.py`, `views.py`, `urls.py` |
| `tests/` | Automated tests (double booking, cancel after start, ownership, tabs, prefixes) | `test_appointments.py` |
| `migrations/` | Unmanaged initial migration matching `accounts` & `lawyers` conventions | `0001_initial.py` |

Note: `backend/appointments/models.py` is a thin re-export shim pointing to `appointments/db/models.py` so Django discovers models automatically while all DB code remains in `appointments/db/`.

### Frontend (`LawAid/frontend/src/`)
| Folder | Responsibility | Key Files |
| --- | --- | --- |
| `api/appointments/` | All appointment API calls (`/api/v1`), mock data fallback, UI/schema mappings | `appointmentsApi.js`, `mockAppointmentsData.js`, `formatMapping.js`, `index.js` |
| `pages/client/appointments/` | `/client/appointments` React page, modals, cards, badges, and styles | `AppointmentsPage.jsx`, `BookingFormModal.jsx`, `AppointmentCard.jsx`, `AppointmentStatusBadge.jsx`, `CancelAppointmentModal.jsx`, `appointments.css`, `index.js` |

### Integration Points
- `LawAid/backend/config/urls.py`: mounts appointment & slot routes under both `/api/` and `/api/v1/`.
- `LawAid/backend/core/management/commands/seed.py`: calls `appointments.db.seed_slots.seed_appointments_and_slots()` (also creates missing `ClientProfile` rows for seeded clients).
- `LawAid/frontend/src/App.jsx`: routes `/client/appointments` to `AppointmentsPage`.
- `LawAid/frontend/src/pages/Lawyers.jsx`: enables **Book Consultation** button inside the verified lawyer profile modal, opening `BookingFormModal` and redirecting to `/client/appointments` upon booking.

---

## API Endpoints (mounted at both `/api/v1/` and `/api/`)

| Method | Path | Role | Description |
| --- | --- | --- | --- |
| `GET` | `/api/v1/lawyers/{lawyer_id}/slots/` | Public | Unbooked future slots of an approved lawyer (`?from=`, `?to=`, default now → +14 days) |
| `GET` | `/api/v1/appointments/` | Client / Lawyer / Admin | Own appointments (`?tab=upcoming\|past`, `?status=`, `?page=`) |
| `POST` | `/api/v1/appointments/` | Client | Book a slot (`lawyer_id`, `slot_id`, `format`, `issue_summary`) — returns `201` or `409` on conflict |
| `GET` | `/api/v1/appointments/{appointment_id}/` | Participant / Admin | Single appointment detail |
| `POST` | `/api/v1/appointments/{appointment_id}/cancel/` | Client / Lawyer | Cancel strictly before `scheduled_start` (`{ reason }` ≥ 5 chars) |
| `GET` | `/api/v1/appointments/{appointment_id}/history/` | Participant / Admin | Immutable status transition history |

### SYS-28 Boundary
All booking, locking (`select_for_update`), double-booking checks, cancellation guards, ownership rules, and SRS 7.7 state transitions live exclusively inside `backend/appointments/services/`. Future SYS-29 (accept/decline/reschedule) and SYS-30 (complete/history) should extend `services/` rather than duplicating logic.

---

## Agreed Format Mapping (UI ↔ Schema)

The database enum `consultation_format` and `docs/api/openapi.yaml` use `video`, `audio`, `chat`, `in_person` (not `online`/`in-person`). The UI presents two clear modes mapped cleanly to the schema enum:

| UI Mode | Schema `format` | UI Label |
| --- | --- | --- |
| Online | `video` | Video Call (Online) |
| Online | `audio` | Audio Call (Online) |
| Online | `chat` | Live Chat (Online) |
| In-Person | `in_person` | In-Person Chamber |

Sending `online` directly to the API returns `400 Bad Request`.

---

## SRS 7.7 State → UI Badge Mapping

| UI Badge | Underlying Schema `appointment_status` values |
| --- | --- |
| `pending` | `slot_reserved`, `payment_pending`, `awaiting_lawyer`, `rescheduled` |
| `confirmed` | `confirmed`, `in_progress` |
| `declined` | `declined` |
| `cancelled` | `cancelled`, `expired`, `refunded` |
| `completed` | `completed`, `payment_released`, `reviewed`, `closed` |
| `disputed` | `disputed` |

Paid bookings start as `slot_reserved` (15-minute `hold_expires_at`). Free bookings (`fee_amount == 0`) start as `awaiting_lawyer`. Both show as **`pending`** in the client list.

---

## Verification & Run Commands

### Backend (inside `.venv`)
```powershell
cd LawAid\backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python manage.py test appointments
python manage.py seed
python manage.py runserver
```

### Frontend
```powershell
cd LawAid\frontend
npm install
npm run build
npm run dev
```

Optional environment variables for frontend:
- `VITE_API_PREFIX=/api/v1` (default)
- `VITE_USE_MOCK_APPOINTMENTS=true` (force mock preview mode)
- `VITE_USE_MOCK_APPOINTMENTS=false` (disable network-failure mock fallback)
