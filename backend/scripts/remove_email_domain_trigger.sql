-- Run ONCE in the Supabase SQL Editor if you ever ran restrict_email_domain.sql.
-- Guests (non-@iitrpr.ac.in emails) cannot sign up while this trigger exists.
-- Safe to run even if the trigger was never created.
DROP TRIGGER IF EXISTS only_iitrpr_emails_trigger ON auth.users;
DROP FUNCTION IF EXISTS public.only_iitrpr_emails();
