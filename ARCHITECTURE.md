# JobHunterAI — Architecture & Phased Implementation Specification (Phase 0)

> **Status:** Design proposal — awaiting approval. No implementation code written yet.
> **Target:** Windows 11, 8 GB RAM, consumer laptop, fully local, no paid APIs.
> **Stack:** Python 3.12+, SQLite (FTS5), Playwright, Pandas, OpenPyXL, CustomTkinter.

---

## 1. Architecture Diagram

### 1.1 Layered overview

```
┌──────────────────────────────────────────────────────────────────────────┐
│ PRESENTATION LAYER  (CustomTkinter)                                        │
│  Dashboard · Search · Review · Skills · Sources · Profiles · Cover Letters │
│  Interview Prep · Recruiter Call · Reports                                 │
│  - Thin views; no business logic. Talk to Services only. Run on UI thread; │
│    long tasks dispatched to a single background worker thread.             │
└───────────────▲────────────────────────────────────────────────────────────┘
                │ (calls services, receives DTOs / progress events)
┌───────────────┴──────────────────────────────────────────────────────────┐
│ APPLICATION / SERVICE LAYER  (orchestration, use-cases)                    │
│  DiscoveryService · MatchingService · TrackingService · CoverLetterService│
│  InterviewPrepService · RecruiterSearchService · ReportingService          │
│  SkillService · ConfigService · NotificationService(future)                │
│  - Coordinate domain + plugins + repositories. Own transactions.           │
│  - Emit ProgressEvent / LogEvent to UI via an event bus (queue).           │
└───────▲───────────────▲────────────────▲──────────────────▲───────────────┘
        │               │                │                  │
┌───────┴──────┐ ┌──────┴───────┐ ┌──────┴────────┐ ┌───────┴──────────────┐
│ DOMAIN LAYER │ │ PLUGIN LAYER │ │ DATA / REPO   │ │ INFRASTRUCTURE        │
│ (pure logic) │ │ (extensible) │ │ LAYER         │ │                       │
│              │ │              │ │               │ │                       │
│ Pipeline     │ │ ScraperReg.  │ │ Repositories  │ │ DB (SQLite+FTS5)      │
│ ScoringRules │ │  BaseScraper │ │  JobRepo      │ │ ConfigStore (xlsx)    │
│ ReqClassifier│ │  *Scraper    │ │  MatchRepo    │ │ FileStore (cv/kb)     │
│ MatchResult  │ │              │ │  AppRepo      │ │ DocGen (docx/pdf)      │
│ ProfileModel │ │ MatcherReg.  │ │  SkillRepo    │ │ Logging               │
│ Job/Skill    │ │  AbstractM.  │ │  SourceRepo   │ │ Browser (Playwright)  │
│ entities     │ │  Hybrid/LLM  │ │  RecruiterRepo│ │ FileWatcher(hot-reload)│
└──────────────┘ └──────────────┘ └───────────────┘ └───────────────────────┘
```

### 1.2 Discovery → Match → Store pipeline (sequential, single browser)

```
[Active Search Profile] ──► DiscoveryService
        │
        ▼
  load enabled Sources (sources.xlsx → SourceRepo)
        │   for each source (SEQUENTIAL, one at a time)
        ▼
  ScraperRegistry.resolve(source) ─► BaseScraper plugin
        │   search() ─► extract_listing() ─► extract_description() ─► normalize_job()
        │   (per-source try/except; failure ⇒ log, mark source FAILED, CONTINUE)
        ▼
  Age filter (>21d skip · missing date ⇒ process once, mark UNKNOWN_DATE)
        ▼
  Dedup by URL (JobRepo: insert-or-touch first_seen/last_seen)
        ▼
  Store RAW job  ─────────────────────────────► jobs table (status=FOUND)
        ▼
  MatchingService.match(job, profile)
        │   MatcherRegistry.active() ─► AbstractMatcher
        ▼
  MatchResult (score, strengths, weaknesses, missing, recs, confidence)
        ▼
  Persist MatchResult + update FTS index + skill-demand counters
        ▼
  UI ProgressEvent (found N, matched N, blocked sources …)
```

---

## 2. Folder Structure

```
Job Hunter AI/
├── ARCHITECTURE.md                 # this document
├── README.md
├── pyproject.toml                  # deps, entry point, tooling config
├── requirements.txt                # pinned runtime deps
├── .env.example                    # optional future API keys (never required)
│
├── jobhunterai/                    # application package (importable)
│   ├── __init__.py
│   ├── main.py                     # app bootstrap (DI wiring, launch UI)
│   ├── settings.py                 # paths, constants, AppConfig dataclass
│   │
│   ├── core/                       # cross-cutting primitives
│   │   ├── events.py               # EventBus, ProgressEvent, LogEvent
│   │   ├── exceptions.py           # ScraperError, BlockedError, ConfigError…
│   │   ├── registry.py             # generic PluginRegistry[T]
│   │   ├── worker.py               # single background worker thread + task queue
│   │   └── result.py               # Result/Either helper for recoverable ops
│   │
│   ├── domain/                     # pure business logic (no I/O)
│   │   ├── models.py               # Job, NormalizedJob, Profile, Skill, MatchResult…
│   │   ├── enums.py                # ApplicationStatus, Priority, Confidence, ReqType
│   │   ├── pipeline.py             # DiscoveryPipeline (orchestrates steps)
│   │   ├── age_filter.py           # 21-day + unknown-date policy
│   │   ├── requirements.py         # RequirementClassifier (Required/Preferred/Bonus)
│   │   └── scoring.py              # scoring rules, penalties, priority bucketing
│   │
│   ├── scrapers/                   # PLUGIN LAYER — scrapers (target: KSA + UAE)
│   │   ├── base.py                 # BaseScraper (ABC)
│   │   ├── registry.py             # ScraperRegistry (auto-discovery)
│   │   ├── browser.py              # PlaywrightBrowser (singleton context)
│   │   ├── bayt.py                 # BaytScraper          (P3)
│   │   ├── gulftalent.py           # GulfTalentScraper    (P3)
│   │   ├── naukrigulf.py           # NaukriGulfScraper    (P3)
│   │   ├── company_career.py       # CompanyCareerScraper (P3 — FIRST-CLASS, config-driven selectors)
│   │   └── linkedin.py             # LinkedInScraper      (P8 — highest anti-bot risk)
│   │
│   ├── matchers/                   # PLUGIN LAYER — matchers
│   │   ├── base.py                 # AbstractMatcher (ABC)
│   │   ├── registry.py             # MatcherRegistry
│   │   ├── hybrid.py               # HybridMatcher (rules + lightweight embedding)
│   │   ├── embedding/              # embedding backends (pluggable)
│   │   │   ├── base.py             # EmbeddingBackend ABC
│   │   │   ├── tfidf.py            # zero-download fallback (scikit-learn)
│   │   │   └── minilm_onnx.py      # optional all-MiniLM-L6-v2 via fastembed/ONNX
│   │   └── future/                 # ollama.py, openai.py, claude.py (stubs only V1)
│   │
│   ├── services/                   # APPLICATION LAYER
│   │   ├── discovery_service.py
│   │   ├── matching_service.py
│   │   ├── tracking_service.py
│   │   ├── skill_service.py        # skill demand, interactive validation
│   │   ├── cover_letter_service.py
│   │   ├── interview_prep_service.py
│   │   ├── recruiter_service.py    # FTS5-backed near-instant search
│   │   ├── reporting_service.py
│   │   └── config_service.py       # reads xlsx, hot-reload, validation
│   │
│   ├── data/                       # DATA / REPO LAYER
│   │   ├── db.py                   # connection mgr, pragmas, migrations runner
│   │   ├── schema.sql              # full DDL (tables + FTS5 + triggers)
│   │   ├── migrations/             # 0001_init.sql, 0002_*.sql …
│   │   └── repositories/
│   │       ├── job_repo.py
│   │       ├── match_repo.py
│   │       ├── application_repo.py
│   │       ├── skill_repo.py
│   │       ├── source_repo.py
│   │       ├── profile_repo.py
│   │       └── recruiter_repo.py   # FTS queries
│   │
│   ├── infra/                      # INFRASTRUCTURE
│   │   ├── config_store.py         # OpenPyXL/Pandas read+validate xlsx
│   │   ├── file_store.py           # CV (PDF/DOCX) + knowledge (md) loaders
│   │   ├── cv_parser.py            # pdfminer/python-docx text extraction
│   │   ├── doc_generator.py        # cover letter DOCX + PDF export
│   │   ├── file_watcher.py         # watchdog-based hot reload
│   │   └── logging_setup.py        # rotating file + UI handler
│   │
│   ├── reports/
│   │   ├── builders.py             # daily/weekly/history/skill-trend builders
│   │   └── excel_export.py         # OpenPyXL workbook writer
│   │
│   └── ui/                         # PRESENTATION
│       ├── app_window.py           # root CTk window, navigation
│       ├── theme.py
│       ├── widgets/                # reusable components
│       └── views/
│           ├── dashboard_view.py
│           ├── search_view.py
│           ├── review_view.py
│           ├── skills_view.py
│           ├── sources_view.py
│           ├── profiles_view.py
│           ├── cover_letter_view.py
│           ├── interview_prep_view.py
│           ├── recruiter_view.py
│           └── reports_view.py
│
├── data/                           # USER DATA (runtime, git-ignored)
│   ├── cv/                         # cv_manual_qa.pdf, cv_automation_qa.docx …
│   ├── knowledge/                  # experience_notes.md, project_notes.md, achievements.md
│   ├── skills.xlsx
│   ├── sources.xlsx
│   ├── search_profiles.xlsx
│   ├── answers.xlsx
│   ├── output/                     # generated cover letters, reports
│   └── jobhunter.db                # SQLite database
│
├── logs/
│   └── jobhunter.log               # rotating
│
├── templates/
│   ├── cover_letter.docx.j2        # docxtpl template
│   └── seed/                       # default xlsx templates shipped with app
│
└── tests/
    ├── unit/                       # domain, scoring, classifier, age filter
    ├── integration/                # repos against temp SQLite, config loading
    ├── plugins/                    # scraper contract tests (recorded HTML fixtures)
    └── fixtures/
```

**Why this shape:** the core (`domain`, `services`, `data`) has **zero import dependency** on any concrete website or matcher. Scrapers and matchers are discovered at runtime through registries, satisfying *"the core application must not depend on specific websites"* and *"no matcher tightly coupled to application logic."*

---

## 3. Database Schema

SQLite with `PRAGMA journal_mode=WAL`, `foreign_keys=ON`, `synchronous=NORMAL`. FTS5 for recruiter search.

```sql
-- ── Configuration mirrors (synced from xlsx on load; xlsx remains source of truth) ──
CREATE TABLE sources (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL UNIQUE,
    base_url      TEXT NOT NULL,
    search_url    TEXT NOT NULL,
    priority      INTEGER NOT NULL DEFAULT 100,
    country       TEXT,
    enabled       INTEGER NOT NULL DEFAULT 1,
    status        TEXT NOT NULL DEFAULT 'OK',     -- OK | BLOCKED | FAILED
    last_run_at   TEXT,
    last_error    TEXT
);

CREATE TABLE search_profiles (
    id              INTEGER PRIMARY KEY,
    name            TEXT NOT NULL UNIQUE,
    job_titles      TEXT,            -- JSON array (parsed from delimited cell)
    locations       TEXT,            -- JSON array
    exclude_keywords TEXT,           -- JSON array
    minimum_score   INTEGER NOT NULL DEFAULT 70,
    enabled         INTEGER NOT NULL DEFAULT 1,
    is_active       INTEGER NOT NULL DEFAULT 0    -- exactly one active (V1)
);

-- ── Skills: xlsx is authoritative; DB caches for matching + provenance ──
CREATE TABLE skills (
    id          INTEGER PRIMARY KEY,
    skill       TEXT NOT NULL,
    skill_norm  TEXT NOT NULL,            -- lowercased/canonical for matching
    category    TEXT,
    level       TEXT,                     -- e.g. Beginner/Intermediate/Expert
    years       REAL,
    last_used   TEXT,
    source      TEXT NOT NULL DEFAULT 'inventory', -- inventory | cv | knowledge | confirmed
    UNIQUE(skill_norm, source)
);

-- ── Jobs: RAW capture first, then normalized fields populated ──
CREATE TABLE jobs (
    id             INTEGER PRIMARY KEY,
    url            TEXT NOT NULL UNIQUE,           -- PRIMARY DEDUP KEY
    source_id      INTEGER REFERENCES sources(id),
    source_name    TEXT,
    company        TEXT,
    title          TEXT,
    location       TEXT,
    description     TEXT,                          -- full text
    raw_html       TEXT,                           -- raw capture (audit / re-parse)
    posting_date   TEXT,                           -- ISO date or NULL
    date_status    TEXT NOT NULL DEFAULT 'KNOWN',  -- KNOWN | UNKNOWN
    age_days       INTEGER,
    first_seen     TEXT NOT NULL,                  -- ISO timestamp
    last_seen      TEXT NOT NULL,
    profile_id     INTEGER REFERENCES search_profiles(id),
    processed      INTEGER NOT NULL DEFAULT 0      -- guards unknown-date re-processing
);
CREATE INDEX idx_jobs_company ON jobs(company);
CREATE INDEX idx_jobs_seen    ON jobs(last_seen);

CREATE TABLE match_results (
    id            INTEGER PRIMARY KEY,
    job_id        INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    profile_id    INTEGER REFERENCES search_profiles(id),
    matcher_name  TEXT NOT NULL,                   -- which matcher produced this
    score         INTEGER NOT NULL,
    priority      TEXT NOT NULL,                   -- HIGH | RECOMMENDED | REVIEW | IGNORE
    confidence    TEXT NOT NULL,                   -- LOW | MEDIUM | HIGH
    strengths     TEXT,                            -- JSON
    weaknesses    TEXT,                            -- JSON
    missing_skills TEXT,                           -- JSON
    recommendations TEXT,                          -- JSON
    cv_suggested  TEXT,                            -- best-fit CV filename
    created_at    TEXT NOT NULL,
    UNIQUE(job_id, profile_id, matcher_name)
);
CREATE INDEX idx_match_score ON match_results(score DESC);

-- ── Application tracking + full history ──
CREATE TABLE applications (
    id            INTEGER PRIMARY KEY,
    job_id        INTEGER NOT NULL UNIQUE REFERENCES jobs(id) ON DELETE CASCADE,
    status        TEXT NOT NULL DEFAULT 'FOUND',   -- FOUND|SAVED|APPLIED|INTERVIEW|REJECTED|OFFER|ARCHIVED
    cv_used       TEXT,
    cover_letter_id INTEGER REFERENCES cover_letters(id),
    notes         TEXT,
    rejection_reason TEXT,                         -- optional; set when status=REJECTED
    applied_at    TEXT,
    updated_at    TEXT NOT NULL
);

CREATE TABLE application_history (
    id            INTEGER PRIMARY KEY,
    application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    from_status   TEXT,
    to_status     TEXT NOT NULL,
    note          TEXT,
    rejection_reason TEXT,                         -- captured at the transition into REJECTED
    changed_at    TEXT NOT NULL
);

-- Per-application recruiter notes / interaction history (timeline, append-only) ──
CREATE TABLE application_notes (
    id            INTEGER PRIMARY KEY,
    application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    kind          TEXT NOT NULL DEFAULT 'GENERAL', -- GENERAL | RECRUITER_CALL | EMAIL | INTERVIEW
    author        TEXT,                            -- recruiter name / contact, optional
    body          TEXT NOT NULL,
    created_at    TEXT NOT NULL
);
CREATE INDEX idx_appnotes_app ON application_notes(application_id, created_at);

CREATE TABLE cover_letters (
    id            INTEGER PRIMARY KEY,
    job_id        INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    cv_used       TEXT,
    docx_path     TEXT,
    pdf_path      TEXT,
    body_text     TEXT,
    created_at    TEXT NOT NULL
);

CREATE TABLE interview_preps (
    id            INTEGER PRIMARY KEY,
    job_id        INTEGER REFERENCES jobs(id) ON DELETE CASCADE,
    topics        TEXT,    -- JSON
    questions     TEXT,    -- JSON
    strengths     TEXT,    -- JSON
    gaps          TEXT,    -- JSON
    recommendations TEXT,  -- JSON
    created_at    TEXT NOT NULL
);

-- ── Question bank (mirror of answers.xlsx, fuzzy-matched at query time) ──
CREATE TABLE question_bank (
    id            INTEGER PRIMARY KEY,
    pattern       TEXT NOT NULL,
    answer        TEXT NOT NULL
);

-- ── Demand intelligence (skills, certs, tools) — powers CV Gap Analysis ──
CREATE TABLE demand_stats (
    id            INTEGER PRIMARY KEY,
    term_norm     TEXT NOT NULL,
    term_display  TEXT,
    kind          TEXT NOT NULL DEFAULT 'SKILL',   -- SKILL | CERTIFICATION | TOOL
    demand_count  INTEGER NOT NULL DEFAULT 0,      -- # jobs requiring it
    missing_count INTEGER NOT NULL DEFAULT 0,      -- # where user lacks it
    last_seen     TEXT,
    UNIQUE(term_norm, kind)
);

-- ── Operational logging (errors, runs) for reports/diagnostics ──
CREATE TABLE run_log (
    id            INTEGER PRIMARY KEY,
    run_id        TEXT NOT NULL,
    stage         TEXT,            -- DISCOVERY|MATCH|REPORT|COVER|…
    source_name   TEXT,
    level         TEXT,            -- INFO|WARN|ERROR
    message       TEXT,
    created_at    TEXT NOT NULL
);

-- ── FTS5 for near-instant Recruiter Call search ──
CREATE VIRTUAL TABLE jobs_fts USING fts5(
    company, title, location, description,
    content='jobs', content_rowid='id',
    tokenize='unicode61'
);
-- triggers keep FTS in sync with jobs
CREATE TRIGGER jobs_ai AFTER INSERT ON jobs BEGIN
  INSERT INTO jobs_fts(rowid, company, title, location, description)
  VALUES (new.id, new.company, new.title, new.location, new.description);
END;
CREATE TRIGGER jobs_ad AFTER DELETE ON jobs BEGIN
  INSERT INTO jobs_fts(jobs_fts, rowid, company, title, location, description)
  VALUES('delete', old.id, old.company, old.title, old.location, old.description);
END;
CREATE TRIGGER jobs_au AFTER UPDATE ON jobs BEGIN
  INSERT INTO jobs_fts(jobs_fts, rowid, company, title, location, description)
  VALUES('delete', old.id, old.company, old.title, old.location, old.description);
  INSERT INTO jobs_fts(rowid, company, title, location, description)
  VALUES (new.id, new.company, new.title, new.location, new.description);
END;

CREATE TABLE schema_version (version INTEGER NOT NULL);
```

**Design notes**
- **xlsx remains the source of truth** for skills/sources/profiles/answers (your configurability principle). DB tables are a *synced cache* refreshed on load and on hot-reload, giving fast joins and FTS while keeping files editable by non-technical users.
- `jobs.processed` flag enforces *"do not repeatedly re-process unknown-date jobs."*
- Recruiter search hits `jobs_fts` joined to `applications`/`match_results`/`cover_letters`/`application_notes` — single indexed query, near-instant, surfacing full recruiter-call context including the notes timeline.
- `applications.rejection_reason` + `application_history.rejection_reason` capture *optional* rejection reasons at the transition into REJECTED, enabling rejection-trend analysis.
- `demand_stats.kind` (SKILL/CERTIFICATION/TOOL) backs the **CV Gap Analysis report**: most-requested skills, certs, tools; most-frequently-missing skills; and rule-derived CV improvement suggestions.

---

## 4. Class Diagram (key contracts)

```
core
  PluginRegistry[T]
    register(key, cls) · resolve(key) -> T · all() -> list[T]
  EventBus
    publish(Event) · subscribe(handler)
  Worker
    submit(callable) · (single thread, FIFO queue)

domain.models  (dataclasses, frozen where possible)
  NormalizedJob(url, company, title, location, description, posting_date,
                date_status, source_name, raw_html)
  Profile(name, job_titles[], locations[], exclude_keywords[], minimum_score)
  Skill(name, category, level, years, last_used, source)
  ProfileBundle(cv_texts{}, skills[], knowledge_text)   # merged matching context
  Requirement(text, type: REQUIRED|PREFERRED|BONUS)
  MatchResult(score:int, priority:Priority, confidence:Confidence,
              strengths[], weaknesses[], missing_skills[], recommendations[],
              cv_suggested:str|None)

scrapers
  «abstract» BaseScraper
    __init__(source: Source, browser: PlaywrightBrowser)
    + search(profile) -> list[ListingRef]          # listing URLs/cards
    + extract_listing(ref) -> PartialJob            # card-level fields
    + extract_description(ref|partial) -> str       # full JD text
    + normalize_job(partial, desc) -> NormalizedJob
    # contract: each method raises ScraperError/BlockedError; never crashes pipeline
  LinkedInScraper · IndeedScraper · BaytScraper · CompanyCareerScraper

matchers
  «abstract» AbstractMatcher
    + name: str
    + match(job: NormalizedJob, bundle: ProfileBundle) -> MatchResult
  HybridMatcher(rules: ScoringRules, classifier: RequirementClassifier,
                embedder: EmbeddingBackend)
  «abstract» EmbeddingBackend
    + embed(texts[]) -> ndarray · + similarity(a,b) -> float
  TfidfBackend · MiniLmOnnxBackend      # (future: OllamaMatcher, OpenAIMatcher…)

domain.pipeline
  DiscoveryPipeline(sources, scraper_registry, age_filter, job_repo,
                    matching_service, event_bus)
    + run(profile) -> RunSummary        # sequential, per-source isolation

services  (each depends on repos + domain + event_bus via constructor injection)
  DiscoveryService · MatchingService · TrackingService · SkillService
  CoverLetterService · InterviewPrepService · RecruiterSearchService
  ReportingService · ConfigService

data.repositories
  JobRepo.upsert_by_url(job) -> (id, is_new) · touch_last_seen(url)
  MatchRepo · ApplicationRepo · SkillRepo · SourceRepo · ProfileRepo
  RecruiterRepo.search(query) -> list[RecruiterHit]

infra
  ConfigStore.load_skills()/load_sources()/load_profiles()/load_answers()
  FileStore.list_cvs() · CvParser.extract_text(path)
  DocGenerator.render_cover_letter(...) -> (docx_path, pdf_path)
  FileWatcher.watch(paths, on_change)
```

Dependency rule: **arrows point inward** — UI → Services → (Domain, Repos, Plugins) → Infra. Domain imports nothing from services/UI.

---

## 5. Plugin Strategy (Scrapers)

- **Contract:** `BaseScraper` ABC with the four mandated methods. A scraper is constructed with its `Source` config row + the shared `PlaywrightBrowser`.
- **Discovery:** `ScraperRegistry` maps a source to a scraper. Resolution order:
  1. Explicit `scraper` column in `sources.xlsx` (e.g. `linkedin`) → registry key.
  2. Domain match on `base_url` (e.g. `linkedin.com` → `LinkedInScraper`).
  3. Fallback → `CompanyCareerScraper` (generic, config-driven selectors).
- **Registration:** decorator `@register_scraper("linkedin")` populates the registry at import; `scrapers/__init__.py` imports the package so all plugins self-register. Adding a website = drop a new file + add a row in `sources.xlsx`. **No core changes.**
- **Isolation & recovery:** the pipeline wraps each source in try/except. `BlockedError`/`ScraperError`/timeouts → log to `run_log`, set `sources.status` to `BLOCKED`/`FAILED`, **continue to next source**. The pipeline never aborts globally.
- **Browser policy:** one `PlaywrightBrowser` singleton, one persistent context, sequential page use, per-step timeouts, polite inter-request delays. (See §9.)
- **Testability:** scrapers tested against **recorded HTML fixtures** (no live network in CI), validating the `normalize_job` contract.

---

## 6. Matcher Strategy

**V1 = HybridMatcher** = deterministic rules + lightweight semantic similarity. Pluggable behind `AbstractMatcher`.

1. **Requirement extraction & classification** (`RequirementClassifier`): split JD into requirement lines; classify each as **Required / Preferred / Bonus** using cue phrases ("must have", "required" → Required; "nice to have", "preferred", "plus" → Preferred/Bonus) + section heuristics.
2. **Skill coverage** against the **merged `ProfileBundle`** (CV texts ∪ Skills Inventory ∪ Knowledge Base). A skill present in *any* source counts as available — satisfies *"skill in inventory but not CV still counts."* Inventory is treated as **most authoritative** for level/years.
3. **Scoring** (`ScoringRules`):
   - Missing **Required** → large penalty.
   - Missing **Preferred** → small penalty.
   - Missing **Bonus** → no penalty; present Bonus → positive points only.
   - Base coverage + semantic title/JD alignment.
4. **Semantic component** (`EmbeddingBackend`, pluggable):
   - **`TfidfBackend`** — scikit-learn, zero model download → guarantees *"functions locally / nothing mandatory."*
   - **`MiniLmOnnxBackend`** — optional `all-MiniLM-L6-v2` via `fastembed`/ONNX (~80 MB, CPU, ~quantized). Better quality; opt-in in settings. **Not an LLM**, fits the "avoid heavy local LLM" constraint.
5. **Output → `MatchResult`**: score (0–100), priority bucket (≥90 HIGH · 80–89 RECOMMENDED · 70–79 REVIEW · <70 IGNORE), confidence (driven by JD completeness / requirement count / date certainty), strengths, weaknesses, missing skills, recommendations, suggested CV.
6. **Interactive skill validation:** when Required/Preferred skills are missing, `SkillService` can prompt *"Do you have X experience?"*; on confirm it writes a `source='confirmed'` skill row (and offers to append to `skills.xlsx`) and **recomputes** the score.
7. **Future matchers** (`OllamaMatcher`, `OpenAIMatcher`, `ClaudeMatcher`, `GeminiMatcher`) implement the same `match()` contract; selected via settings. No application code changes — only registry selection.

---

## 7. Implementation Roadmap (phase-by-phase)

| Phase | Deliverable | Key components | Exit criteria |
|------|-------------|----------------|---------------|
| **P0** | *This document* | — | Architecture approved |
| **P1 — Foundation** | Skeleton + DB + config | settings, `db.py`+schema+migrations, `ConfigStore`, seed xlsx templates, logging, `EventBus`, `Worker`, DI bootstrap | App starts; DB initializes; xlsx loads & validates; logs write |
| **P2 — Domain & Matching (offline)** | Matching on sample JDs | `models`, `RequirementClassifier`, `ScoringRules`, `HybridMatcher`, `TfidfBackend`, `ProfileBundle` (CV/KB/skills load via `CvParser`+`FileStore`) | Given a pasted JD + profile, produce a full `MatchResult`; unit tests pass |
| **P3 — Scraping core** | Sequential discovery | `PlaywrightBrowser`, `BaseScraper`, `ScraperRegistry`, `DiscoveryPipeline`, age filter, dedup, failure recovery; **first-class scrapers: Bayt, GulfTalent, NaukriGulf, CompanyCareer** (built in that order) | Run active profile → jobs stored, dedup works, one source can fail without aborting |
| **P4 — Tracking & Recruiter** | Persistence + FTS | `applications`+history, status transitions, FTS5 wiring, `RecruiterSearchService` | Move job through statuses; recruiter search returns full context near-instant |
| **P5 — UI** | CustomTkinter dashboard | `app_window` + all 9 views, background worker integration, progress UI | All listed dashboard actions usable end-to-end |
| **P6 — Generation** | Cover letters + interview prep | `DocGenerator` (DOCX+PDF, KB-prioritized narrative), `InterviewPrepService` | Generate letter & prep sheet from a matched job |
| **P7 — Intelligence & Reports** | Demand + CV Gap + Excel | `demand_stats` aggregation, `SkillService` reports, `ReportingService`, **CV Gap Analysis report** (most-requested skills/certs/tools, most-missing skills, suggested CV improvements), rejection-reason trends, `excel_export` | Daily/weekly/history/skill-trend + CV-gap exports produced |
| **P8 — Hot reload & hardening** | `FileWatcher`, more scrapers, MiniLM backend, polish | `file_watcher`, LinkedIn scraper, `MiniLmOnnxBackend` | Editing xlsx reloads live; ≥3 sources; stable on 8 GB |
| **Future** | Notifications, semi-auto apply, LLM matchers, analytics | `NotificationService`, matcher plugins | (post-V1) |

---

## 8. Risk Assessment

| # | Risk | Likelihood | Impact | Mitigation |
|---|------|-----------|--------|------------|
| R1 | **Anti-bot / CAPTCHA** (esp. LinkedIn, Indeed) blocks scraping | High | High | Per-source isolation + `BLOCKED` status; persistent context to reuse session; human-paced delays; **start with friendlier sources (Bayt/company pages)**; LinkedIn deferred to P8. Treat each source as best-effort. |
| R2 | **Site DOM changes** break selectors | High | Medium | Selectors live in scraper plugins only; contract tests on fixtures catch drift; failures isolated, logged, surfaced in UI. |
| R3 | **Legal/ToS** of scraping target sites | Med | High–legal | User-supplied sources only; respect robots/rate; document that responsibility for source choice rests with the user; no auto-apply in V1. |
| R4 | **Memory pressure on 8 GB** (browser + embeddings + UI) | Med | High | Single browser/context; sequential; stream & batch DB writes; TF-IDF default; MiniLM opt-in & quantized; close pages promptly. (See §9.) |
| R5 | **PDF/DOCX parsing variance** | Med | Med | Robust extractors (pdfminer.six / python-docx); cache extracted text; degrade gracefully if a CV won't parse. |
| R6 | **Requirement classification accuracy** (rule-based) | Med | Med | Confidence field communicates uncertainty; interactive validation; upgradeable to LLM matcher later without refactor. |
| R7 | **PDF export on Windows without Office** | Med | Low | Generate DOCX always; PDF via `docx2pdf` (needs Word) **or** ReportLab fallback so PDF never hard-depends on Office. |
| R8 | **Xlsx hot-reload races** with running pipeline | Low | Med | Debounced `FileWatcher`; reload only between pipeline runs / atomic config swap; validation before applying. |
| R9 | **GUI freeze** during scraping | Med | Med | All long work on single `Worker` thread; UI updates via thread-safe event queue polled by Tk `after()`. |
| R10 | **DB corruption / concurrent writes** | Low | High | WAL mode; single writer (worker thread); migrations versioned; periodic VACUUM. |

**Assumptions:** user provides their own source URLs and CVs; one active profile at a time (V1); network access available when scraping; Python 3.12 + Playwright browsers installable on the machine; English-language JDs primarily (tokenizer assumption).

---

## 9. Memory / Performance Analysis (8 GB target)

| Component | Strategy | Approx. footprint |
|-----------|----------|-------------------|
| Playwright | **1 browser, 1 persistent context**, sequential pages, close page after each JD, hard per-step timeouts | Chromium ~300–500 MB resident (dominant cost) |
| Matching — TF-IDF (default) | Vectorize per-run corpus, sparse matrices, no model load | < 50 MB |
| Matching — MiniLM ONNX (opt-in) | Quantized `all-MiniLM-L6-v2`, batch encode, lazy-loaded only when enabled | ~150–250 MB when active |
| SQLite | WAL, indexed, streamed inserts in transactions, FTS5 incremental via triggers | tens of MB |
| Pandas/OpenPyXL | Load xlsx on demand, release after sync to DB | small/transient |
| CustomTkinter UI | Lightweight; virtualize/paginate large job lists; lazy-load views | ~50–100 MB |

**Performance principles:** sequential scraping (no parallel browsers); batch DB writes per source; FTS5 keeps recruiter search O(index) for near-instant response; embeddings computed once per job and cached; reports built via SQL aggregation not in-memory loops. **Peak budget target: well under 1.5 GB** with TF-IDF, leaving headroom on an 8 GB machine.

---

## 10. Decision Log (CONFIRMED with user)

1. ✅ **Embedding default = TF-IDF**, MiniLM-ONNX optional. (Keeps "nothing mandatory, all local"; avoids forcing an 80 MB download.)
2. ✅ **Target markets (priority order): Saudi Arabia (onsite) → UAE → Qatar.** User is based in **Riyadh** and the search is **onsite-first**. **First-class sources: Bayt, GulfTalent, NaukriGulf, and company career pages** (`CompanyCareerScraper`, config-driven), all built in P3 in that order. **LinkedIn deferred to P8** (highest anti-bot risk, likely needs persistent session/cookies). Seed `sources.xlsx` ships with Bayt/GulfTalent/NaukriGulf plus example company-career rows, `Country` = SA/AE/QA.

6. ✅ **Application tracking enhancements:** optional **rejection reasons** (`applications.rejection_reason`, captured into history on the REJECTED transition) and a **per-application recruiter notes/history timeline** (`application_notes`, append-only, typed GENERAL/RECRUITER_CALL/EMAIL/INTERVIEW), surfaced in Recruiter Call mode.
7. ✅ **CV Gap Analysis report** (P7): most-requested skills, certifications, and tools; most-frequently-missing skills; and rule-derived suggested CV improvements — backed by `demand_stats.kind`.
3. ✅ **xlsx = source of truth, DB = synced cache.** Edits in files win; UI edits write back to xlsx.
4. **PDF export via ReportLab fallback** so it never hard-requires MS Word.
5. **One active search profile** enforced at the DB/service level (V1), matching the spec.

> **Urgency / timeline:** user's current contract ends ~**mid-July 2026** — short runway, this is time-critical.
> Implications for the plan: get a **usable end-to-end slice fast** (P1→P3 with Bayt) before polishing. Favor breadth of *working* discovery + matching over completeness of every feature.
>
> **Region/onsite scoring:** matcher must (a) **prefer onsite KSA**, then UAE, then Qatar, and (b) handle GCC location variants — "Riyadh", "Jeddah", "Dammam", "Dubai", "Abu Dhabi", "Doha", "KSA", "Saudi Arabia", "UAE", "Qatar". Location/country becomes a **scoring factor and a profile filter**, with a configurable country-priority weighting in `search_profiles.xlsx`.

---

*End of Phase 0. Awaiting approval before writing implementation code. On approval I will begin with Phase 1 (Foundation).*
