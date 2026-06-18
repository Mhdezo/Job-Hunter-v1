-- ===========================================================================
-- migration 0002: capture a recruiter/application email parsed from the JD.
-- Many GCC roles (and recruiter posts) say "send your CV to X@company.com".
-- ===========================================================================
ALTER TABLE jobs ADD COLUMN contact_email TEXT;
