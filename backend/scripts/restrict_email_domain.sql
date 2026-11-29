-- DO NOT USE together with guest access. This trigger rejects EVERY non-@iitrpr.ac.in signup,
-- including guests who have a valid invitation code. The backend now enforces the domain rule
-- (institute emails = permanent, everyone else = invitation code needed), so the trigger is not needed.
-- If you already ran it, remove it with scripts/remove_email_domain_trigger.sql.
--
-- (Original, kept only for projects that do not want guests:)
-- Only allow @iitrpr.ac.in emails to sign up (enforced inside Supabase).
CREATE OR REPLACE FUNCTION public.only_iitrpr_emails()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.email NOT ILIKE '%@iitrpr.ac.in' THEN
    RAISE EXCEPTION 'Only @iitrpr.ac.in email addresses can sign up';
  END IF;
  RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS only_iitrpr_emails_trigger ON auth.users;
CREATE TRIGGER only_iitrpr_emails_trigger
BEFORE INSERT ON auth.users
FOR EACH ROW EXECUTE FUNCTION public.only_iitrpr_emails();
