# UniRide database schema notes

This document describes the tables implemented in `app/models.py`.

| Table | Purpose |
|---|---|
| `profiles` | Application profile linked to the same UUID as Supabase Auth; app role/status |
| `parking_zones` | Approved parking areas and radius |
| `bicycles` | QR identifier, current state, zone and last known location |
| `rides` | Student/bicycle ride lifecycle and start/end snapshots |
| `hardware_devices` | One registered controller per bicycle |
| `hardware_commands` | Idempotent command queue and execution status |
| `problem_reports` | Student reports linked to bicycle, reporter, optional ride |
| `maintenance_records` | Maintenance work and optional report/assignee |
| `ride_location_events` | Location samples recorded during a ride |
| `audit_logs` | Actor, action, entity and JSONB details |
| `guest_invitations` | Admin-created invitation codes (hashed) that let non-institute users sign up for a limited time |

## Constraints

- All primary keys use UUID.
- `profiles.id` must equal the UUID returned by Supabase Auth.
- `profiles.role` is `student` or `admin`; `account_status` is `active` or `suspended`.
- `profiles.user_type` is `institutional` (never expires, `expires_at` NULL) or `guest` (must have `expires_at`). `email` is copied from Supabase Auth for admin screens. Existing rows default to `institutional`.
- `guest_invitations` stores only a SHA-256 hash of each code. `used_count` can never exceed `max_uses`; `expires_at` is the last moment the code can be redeemed; `duration_days` is how long the guest keeps access after redeeming.
- Bicycle status: `available`, `reserved`, `in_use`, `maintenance`, `offline`.
- Ride status: `pending_start`, `active`, `pending_end`, `completed`, `cancelled`.
- PostgreSQL partial unique indexes allow at most one unfinished ride per user and per bicycle (`pending_start`, `active`, `pending_end`).
- QR code IDs, roll numbers (when present), hardware device identifiers, hardware-to-bicycle mapping and command idempotency keys are unique.
- Parking zone radius must be positive; hardware battery level, when present, must be between 0 and 100.
- Foreign keys specify deletion behavior to protect historical ride/report records.
