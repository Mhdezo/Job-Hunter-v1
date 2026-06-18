-- ===========================================================================
-- JobHunterAI — migration 0001: initial schema
-- Authoritative DDL. Applied by jobhunterai.data.db.Database.migrate().
-- Conventions:
--   * Timestamps/dates stored as ISO-8601 TEXT (UTC for timestamps).
--   * Boolean flags as INTEGER 0/1.
--   * List-valued config columns stored as JSON TEXT.
-- ===========================================================================

-- ── Configuration mirrors (xlsx = source of truth; these are synced caches) ──
CREATE TABLE sources (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL UNIQUE,
    base_url      TEXT NOT NULL,
    search_url    TEXT NOT NULL,
    priority      INTEGER NOT NULL DEFAULT 100,
    country       TEXT,
    enabled       INTEGER NOT NULL DEFAULT 1,
    status        TEXT NOT NULL DEFAULT 'OK',        -- OK | BLOCKED | FAILED
    last_run_at   TEXT,
    last_error    TEXT
);

CREATE TABLE search_profiles (
    id               INTEGER PRIMARY KEY,
    name             TEXT NOT NULL UNIQUE,
    job_titles       TEXT,                           -- JSON array
    locations        TEXT,                           -- JSON array
    exclude_keywords TEXT,                           -- JSON array
    minimum_score    INTEGER NOT NULL DEFAULT 70,
    enabled          INTEGER NOT NULL DEFAULT 1,
    is_active        INTEGER NOT NULL DEFAULT 0       -- exactly one active in V1
);

-- ── Skills: xlsx authoritative; DB caches for matching + provenance ──
CREATE TABLE skills (
    id          INTEGER PRIMARY KEY,
    skill       TEXT NOT NULL,
    skill_norm  TEXT NOT NULL,                        -- canonical lowercased form
    category    TEXT,
    level       TEXT,
    years       REAL,
    last_used   TEXT,
    source      TEXT NOT NULL DEFAULT 'inventory',    -- inventory | cv | knowledge | confirmed
    UNIQUE(skill_norm, source)
);

-- ── Jobs: RAW capture first, normalized fields populated after ──
CREATE TABLE jobs (
    id            INTEGER PRIMARY KEY,
    url           TEXT NOT NULL UNIQUE,               -- PRIMARY DEDUP KEY
    source_id     INTEGER REFERENCES sources(id),
    source_name   TEXT,
    company       TEXT,
    title         TEXT,
    location      TEXT,
    description   TEXT,
    raw_html      TEXT,
    posting_date  TEXT,                               -- ISO date or NULL
    date_status   TEXT NOT NULL DEFAULT 'KNOWN',      -- KNOWN | UNKNOWN
    age_days      INTEGER,
    first_seen    TEXT NOT NULL,
    last_seen     TEXT NOT NULL,
    profile_id    INTEGER REFERENCES search_profiles(id),
    processed     INTEGER NOT NULL DEFAULT 0          -- guards unknown-date reprocessing
);
CREATE INDEX idx_jobs_company ON jobs(company);
CREATE INDEX idx_jobs_seen    ON jobs(last_seen);

CREATE TABLE match_results (
    id              INTEGER PRIMARY KEY,
    job_id          INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    profile_id      INTEGER REFERENCES search_profiles(id),
    matcher_name    TEXT NOT NULL,
    score           INTEGER NOT NULL,
    priority        TEXT NOT NULL,                    -- HIGH | RECOMMENDED | REVIEW | IGNORE
    confidence      TEXT NOT NULL,                    -- LOW | MEDIUM | HIGH
    strengths       TEXT,                             -- JSON
    weaknesses      TEXT,                             -- JSON
    missing_skills  TEXT,                             -- JSON
    recommendations TEXT,                             -- JSON
    cv_suggested    TEXT,
    created_at      TEXT NOT NULL,
    UNIQUE(job_id, profile_id, matcher_name)
);
CREATE INDEX idx_match_score ON match_results(score DESC);

-- ── Application tracking + history ──
CREATE TABLE cover_letters (
    id          INTEGER PRIMARY KEY,
    job_id      INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    cv_used     TEXT,
    docx_path   TEXT,
    pdf_path    TEXT,
    body_text   TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE applications (
    id               INTEGER PRIMARY KEY,
    job_id           INTEGER NOT NULL UNIQUE REFERENCES jobs(id) ON DELETE CASCADE,
    status           TEXT NOT NULL DEFAULT 'FOUND',   -- FOUND|SAVED|APPLIED|INTERVIEW|REJECTED|OFFER|ARCHIVED
    cv_used          TEXT,
    cover_letter_id  INTEGER REFERENCES cover_letters(id),
    notes            TEXT,
    rejection_reason TEXT,                            -- optional; set on REJECTED
    applied_at       TEXT,
    updated_at       TEXT NOT NULL
);

CREATE TABLE application_history (
    id               INTEGER PRIMARY KEY,
    application_id   INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    from_status      TEXT,
    to_status        TEXT NOT NULL,
    note             TEXT,
    rejection_reason TEXT,                            -- captured at transition into REJECTED
    changed_at       TEXT NOT NULL
);

-- Per-application recruiter notes / interaction timeline (append-only) ──
CREATE TABLE application_notes (
    id             INTEGER PRIMARY KEY,
    application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    kind           TEXT NOT NULL DEFAULT 'GENERAL',   -- GENERAL|RECRUITER_CALL|EMAIL|INTERVIEW
    author         TEXT,
    body           TEXT NOT NULL,
    created_at     TEXT NOT NULL
);
CREATE INDEX idx_appnotes_app ON application_notes(application_id, created_at);

CREATE TABLE interview_preps (
    id              INTEGER PRIMARY KEY,
    job_id          INTEGER REFERENCES jobs(id) ON DELETE CASCADE,
    topics          TEXT,                             -- JSON
    questions       TEXT,                             -- JSON
    strengths       TEXT,                             -- JSON
    gaps            TEXT,                             -- JSON
    recommendations TEXT,                             -- JSON
    created_at      TEXT NOT NULL
);

-- ── Question bank (mirror of answers.xlsx; fuzzy-matched at query time) ──
CREATE TABLE question_bank (
    id      INTEGER PRIMARY KEY,
    pattern TEXT NOT NULL,
    answer  TEXT NOT NULL
);

-- ── Demand intelligence (skills/certs/tools) → powers CV Gap Analysis ──
CREATE TABLE demand_stats (
    id            INTEGER PRIMARY KEY,
    term_norm     TEXT NOT NULL,
    term_display  TEXT,
    kind          TEXT NOT NULL DEFAULT 'SKILL',      -- SKILL | CERTIFICATION | TOOL
    demand_count  INTEGER NOT NULL DEFAULT 0,
    missing_count INTEGER NOT NULL DEFAULT 0,
    last_seen     TEXT,
    UNIQUE(term_norm, kind)
);

-- ── Operational run/error log (diagnostics + reports) ──
CREATE TABLE run_log (
    id          INTEGER PRIMARY KEY,
    run_id      TEXT NOT NULL,
    stage       TEXT,                                 -- DISCOVERY|MATCH|REPORT|COVER|...
    source_name TEXT,
    level       TEXT,                                 -- INFO|WARN|ERROR
    message     TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX idx_runlog_run ON run_log(run_id);

-- ── FTS5 full-text index for near-instant Recruiter Call search ──
CREATE VIRTUAL TABLE jobs_fts USING fts5(
    company, title, location, description,
    content='jobs', content_rowid='id',
    tokenize='unicode61'
);

CREATE TRIGGER jobs_ai AFTER INSERT ON jobs BEGIN
    INSERT INTO jobs_fts(rowid, company, title, location, description)
    VALUES (new.id, new.company, new.title, new.location, new.description);
END;

CREATE TRIGGER jobs_ad AFTER DELETE ON jobs BEGIN
    INSERT INTO jobs_fts(jobs_fts, rowid, company, title, location, description)
    VALUES ('delete', old.id, old.company, old.title, old.location, old.description);
END;

CREATE TRIGGER jobs_au AFTER UPDATE ON jobs BEGIN
    INSERT INTO jobs_fts(jobs_fts, rowid, company, title, location, description)
    VALUES ('delete', old.id, old.company, old.title, old.location, old.description);
    INSERT INTO jobs_fts(rowid, company, title, location, description)
    VALUES (new.id, new.company, new.title, new.location, new.description);
END;
