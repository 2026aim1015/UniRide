# Guest access (temporary accounts for visitors)

IIT Ropar users keep working exactly as before. Visitors, students from other colleges and event
participants can now use UniRide **for a limited time**, but only if an admin gives them an invitation code.

| Who | How they get in | Access |
|---|---|---|
| `@iitrpr.ac.in` email | Sign up normally | Permanent |
| Any other email | Sign up **with an invitation code** | Until the expiry date; then blocked automatically |

## How it works
1. An admin opens **Guest access** in the admin sidebar and clicks **Generate invitation** (choose days of access, how many people can use it, optional guest email; with an email the code is also emailed to the guest, see below). The code (e.g. `GUEST-8X29-K4QP-7TMD`) is shown **once**. Only its hash is stored.
2. The guest opens the sign-up page and types their email. Because it is not an `@iitrpr.ac.in` email, an **Invitation code** box appears. The code is checked before the account is created.
3. The guest's access clock starts at their **first sign-in** (access = number of days chosen by the admin).
4. Every API request checks the expiry on the **server** (`current_profile()` in `app/auth.py`). After expiry the guest sees an "access ended" page and every API call returns 403, even if they are still logged in.
5. The admin can **Extend** or **Revoke** a guest at any time. A guest with a new code can also enter it on the "access ended" page.

Security notes: the rule is enforced by the backend (the frontend only mirrors it); codes are random (~60 bits), hashed, can be limited to one email, and have their own expiry; the database tables have row level security on so the public Supabase key cannot read them.

## Emailing the code to the guest
If the admin types the guest's email when generating the invitation, the backend **emails the code straight to that address** (instructions, access length and the date the code stops working are included). The code is still shown on screen once, as a backup. If the email cannot be sent, the invitation is **still saved** and the screen says why, so you can copy the code and send it yourself. Codes made without an email address are not emailed (nobody to send them to).

This needs an SMTP account on the backend. Set these in `backend/.env` (or your host's environment variables) and restart:

| Variable | Example (Gmail) | Notes |
|---|---|---|
| `SMTP_HOST` | `smtp.gmail.com` | empty = emailing switched off |
| `SMTP_PORT` | `587` | 587 uses STARTTLS, 465 uses SSL (picked automatically) |
| `SMTP_USER` | `yourname@gmail.com` | |
| `SMTP_PASSWORD` | 16-character Google **App password** | needs 2-step verification; not your normal password |
| `SMTP_FROM` | `yourname@gmail.com` | optional, defaults to `SMTP_USER` |
| `APP_URL` | `https://uniride.example.com` | link shown in the email; defaults to the first `CORS_ORIGINS` entry |

Brevo, Resend, Amazon SES or the institute's own mail server work the same way: copy the host, port, user and password they give you.

## "Too many attempts. Please wait a few minutes" when signing up
That message is Supabase's **email rate limit**. Supabase's built-in email service is for testing only and sends **2 emails per hour for the whole project** (sign-up confirmations and password resets share that). Fix it once:
1. In Supabase open **Authentication > Emails > SMTP Settings** (older dashboards: Settings > Authentication > SMTP Settings), switch on **Custom SMTP** and enter the same SMTP details as above.
2. Open **Authentication > Rate Limits** and raise **Emails sent per hour** (for example to 100).
3. While you wait for the limit to clear (about an hour), you can create a test user without any email: **Authentication > Users > Add user > Create new user**, tick **Auto Confirm User**.

UniRide's own limiter is a different thing: it answers "Too many requests. Please slow down and try again shortly." and clears within a minute.

## What you must do on Supabase / your server (one time)
1. **Create the new columns and table.** Pick ONE:
   - Normal way: from `backend/` run `alembic upgrade head` (the Docker image already does this on start).
   - Or paste `backend/scripts/guest_access.sql` into the Supabase **SQL Editor** and Run, then from `backend/` run `alembic stamp head`.
2. **Remove the old email-domain trigger** (only if you ever ran `restrict_email_domain.sql`): paste `backend/scripts/remove_email_domain_trigger.sql` in the SQL Editor and Run. Otherwise Supabase rejects every guest sign-up.
3. **Set `INSTITUTE_EMAIL_DOMAIN=iitrpr.ac.in`** in `backend/.env` (default is already `iitrpr.ac.in`) and **`VITE_ALLOWED_EMAIL_DOMAIN=iitrpr.ac.in`** in `frontend/.env.local`. Restart both.
4. (Recommended) Run `backend/scripts/enable_rls.sql` again, then `verify_rls.sql`: `guest_invitations` must show `rls_enabled = true` and counts of 0.
5. In Supabase **Authentication > Providers > Email**, keep "Confirm email" ON (guests must own the email they register with).
6. Make sure you have an admin (`backend/scripts/promote_admin.sql`).

Existing users are not affected: they become "institutional" with no expiry. If someone who registered earlier with a non-IIT email should become a guest, run in the SQL Editor:
`UPDATE profiles SET user_type='guest', expires_at = now() + interval '7 days' WHERE email = 'person@gmail.com';`

## How to test
**Automated (backend).** Needs a throw-away PostgreSQL database (it is wiped!):
```
cd backend
pip install -r requirements-dev.txt
TEST_DATABASE_URL=postgresql+psycopg://USER:PASS@localhost/uniride_test python -m pytest -q
```
`tests/test_guest_access.py` covers: institute users, look-alike domains, no code, valid/used/email-bound/multi-use/revoked/expired codes, two people racing for the last use, expiry, extend, revoke, renewal with a new code, and admin-only endpoints.

**By hand (full app).**
1. Start backend and frontend (see README). Sign in as your admin, open **Guest access**, create an invitation: 1 day, 1 registration. Copy the code.
2. Open a private window. **Create account** with a non-IIT email (for example a Gmail address). The invitation code box appears. Try a wrong code first: you should see "This invitation code is not valid...". Then use the right one, confirm the email, sign in. The top of the page shows "Guest access · ends ...".
3. Try the same code with another email: it must be refused (single use).
4. Sign up with an `@iitrpr.ac.in` email: no code box, no banner, no expiry.
5. **Test expiry without waiting a day.** In the Supabase SQL Editor:
   `UPDATE profiles SET expires_at = now() - interval '1 minute' WHERE email = 'your-guest@gmail.com';`
   Refresh the guest's browser: the "access ended" page appears.
6. As admin, press **Extend** (+3 days) on that guest and have them refresh: they are back in. Press **Revoke**: they are out again.
7. Create a new code, enter it on the "access ended" page as the expired guest: access returns.

**Known limit.** If a guest's access ends in the middle of a ride, they cannot end it (every API call is refused). An admin can cancel it from **Ride records**, or extend the guest first.
