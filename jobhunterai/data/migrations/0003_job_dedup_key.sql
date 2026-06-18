-- ===========================================================================
-- migration 0003: cross-source dedupe key.
-- The same role often appears from multiple sources (JSearch + LinkedIn API +
-- a company board) under different URLs. dedup_key = normalized title|company
-- lets the review list collapse them to one entry (keeping the best score),
-- while all rows remain for recruiter search.
-- ===========================================================================
ALTER TABLE jobs ADD COLUMN dedup_key TEXT;
CREATE INDEX IF NOT EXISTS idx_jobs_dedup ON jobs(dedup_key);
-- Backfill existing rows (new rows are keyed in Python with full normalization).
UPDATE jobs SET dedup_key = lower(trim(title)) || '|' || lower(trim(coalesce(company, '')))
WHERE dedup_key IS NULL;
