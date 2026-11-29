-- Guest access (temporary invitation-based accounts) for UniRide.
-- Run ONCE in the Supabase SQL Editor *only if you do NOT use `alembic upgrade head`*.
-- (If your backend Docker image runs `alembic upgrade head` on start, migration 0002 already
--  does all of this. Running both is harmless: every statement below is safe to repeat.)
--
-- Existing users are kept: they become user_type = 'institutional' with no expiry.

ALTER TABLE public.profiles ADD COLUMN IF NOT EXISTS email       text;
ALTER TABLE public.profiles ADD COLUMN IF NOT EXISTS user_type   text NOT NULL DEFAULT 'institutional';
ALTER TABLE public.profiles ADD COLUMN IF NOT EXISTS expires_at  timestamptz;
ALTER TABLE public.profiles ADD COLUMN IF NOT EXISTS invited_by  uuid;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_profiles_invited_by') THEN
    ALTER TABLE public.profiles ADD CONSTRAINT fk_profiles_invited_by
      FOREIGN KEY (invited_by) REFERENCES public.profiles (id) ON DELETE SET NULL;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_profiles_user_type') THEN
    ALTER TABLE public.profiles ADD CONSTRAINT ck_profiles_user_type
      CHECK (user_type IN ('institutional', 'guest'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_profiles_guest_has_expiry') THEN
    ALTER TABLE public.profiles ADD CONSTRAINT ck_profiles_guest_has_expiry
      CHECK (user_type <> 'guest' OR expires_at IS NOT NULL);
  END IF;
END $$;

CREATE TABLE IF NOT EXISTS public.guest_invitations (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code_hash     text NOT NULL UNIQUE,
  code_hint     text NOT NULL,
  email         text,
  duration_days integer NOT NULL CONSTRAINT ck_guest_invitations_duration CHECK (duration_days > 0),
  max_uses      integer NOT NULL DEFAULT 1 CONSTRAINT ck_guest_invitations_max_uses CHECK (max_uses > 0),
  used_count    integer NOT NULL DEFAULT 0,
  expires_at    timestamptz NOT NULL,
  is_active     boolean NOT NULL DEFAULT true,
  note          text,
  created_by    uuid REFERENCES public.profiles (id) ON DELETE SET NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_guest_invitations_used_count CHECK (used_count >= 0 AND used_count <= max_uses)
);

-- Same protection as every other table: the public key must not be able to read invitation hashes.
ALTER TABLE public.guest_invitations ENABLE ROW LEVEL SECURITY;

-- Only needed if you used this script instead of Alembic: tell Alembic that 0002 is applied,
-- otherwise `alembic upgrade head` will try to create these columns again and fail.
--   (run from the backend/ folder)   alembic stamp head
