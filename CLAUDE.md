# CLAUDE.md — JobHunterAI

Guidance for Claude Code working in this repo. Full design in `ARCHITECTURE.md`; future ideas in
`ROADMAP.md`; detailed decision history in the private memory index.

## What this is
A **local Windows desktop app** = Personal ATS + job-intelligence + career/interview assistant for a
GCC job search (**Saudi Arabia → UAE → Qatar**, onsite-first). V1 = discover, match, track, intelligence.
**V1 never auto-submits applications and never emails recruiters on its own.** All local; no paid/cloud
dependency (RapidAPI keys are the user's own free-tier keys). End user: a Senior QA
(fintech/banking/payments) based in Riyadh.

## Environment (important)
- Python **3.13** via the **`py`** launcher (NO `python` on PATH). Use **PowerShell** (the Bash tool has no python).
- Run app:   `py -3 -m jobhunterai [command]`
- Run tests: `py -3 -m pytest tests/ -q -W ignore::DeprecationWarning`   (45 tests, all pass)
- Deps installed globally: playwright(+chromium), pdfminer.six, python-docx, rapidfuzz, scikit-learn,
  numpy, openpyxl, reportlab, customtkinter. (TF-IDF matcher is pure-stdlib; sklearn unused so far.)

## CLI commands
- (no command) / `ui`            — launch the CustomTkinter dashboard (default landing = Dashboard)
- `discover [--headless] [--sources "A,B"]` — run discovery (visible browser by default; pick sources)
- `jobs [--min N --priority P]`  — list saved jobs (collapsed dupes, #id, ✉ email, links)
- `match <jd.txt> [--title --company --location --profile]` — score a pasted JD
- `add [--title --company --location --url --file jd.txt]`  — manually add a found job & score it
- `apply <id> [--cv --note]` · `status <id> <STATUS> [--reason --note]` · `note <id> "..." [--kind --author]`
- `track [--status]` · `recruiter <query> [--detail <id>]`
- `cover <id> [--cv]` · `prep <id>` · `report [--type cv-gap|full]`
- `onboard [--apply]`            — read CV → suggest/add skills to skills.csv
- `usage`                        — monthly API request counts vs free limits
- `login [--url]`                — open browser to sign into LinkedIn (saves persistent session)
- `telegram-setup` · `notify-test` — set up / test notifications

## Layout
- **Code:** `jobhunterai/` — `core` (events, worker, registry, container, exceptions), `domain` (models,
  enums, vocab, scoring, requirements, relevance, locations, age_filter, pipeline, config_models),
  `scrapers`, `matchers`, `services`, `data` (db + migrations + repositories), `infra`, `reports`, `ui`.
- **User data (git-ignored, `data/*.csv|json` + db):** `jobhunter.db`, config CSVs, `api_keys.csv`,
  `notifications.csv`, `api_usage.json`, `salary_cache.json`, `cv/`, `knowledge/`, `output/`, `.browser/`.
- **Config CSVs (source of truth; NOT xlsx — xlsx corrupted when opened in PyCharm):** `skills.csv`,
  `sources.csv`, `search_profiles.csv`, `answers.csv`. Multi-value cells use `;`. SQLite = synced cache.
- **Dev scripts** (`py -3 scripts/<x>.py`): inspect_jobs, probe_boards, probe_smartrecruiters, debug_bayt,
  debug_activejobs, debug_linkedinapi, rematch, reset_jobs, prune_irrelevant, check_keys, ui_smoke, tamara_qa.
- **Tests:** `tests/` (foundation, matching, discovery, tracking, cover_letter, reports, interview, relevance).

## Sources / scrapers (14 registered)
Registry in `scrapers/base.py`; resolve by source name → domain → fallback `company-career`.
- **Aggregator APIs (keyed, GCC):** `jsearch` (Google Jobs, main), `active-jobs` (Active Jobs DB — direct
  apply links + hiring-manager email), `linkedin-api` (Bebity LinkedIn Job Search), `jooble`, `indeed`
  (indeed12). All fan out over profile titles × countries; usage-tracked; quota-aware (stop on 429/Blocked).
  - `indeed` is DELIBERATELY FRUGAL: free tier ~25 req/mo and KSA is full of construction "QA/QC". So it
    searches a tiny set (INDEED_MAX_TITLES=2 × localities), drops irrelevant hits via the relevance filter
    FIRST, then fetches full JD for only the top survivors (INDEED_DETAIL_FETCHES=6/run); rest kept
    title-only. search hit has NO description (detail fetch = +1 request each). UAE results are clean
    software-QA; KSA mostly construction (relevance gate filters it).
  - **Probed-and-SKIPPED RapidAPI siblings (don't wire — wasteful/redundant):** `linkedin-jobs-api2`
    (5 req/MONTH — useless, dup of linkedin-api), `job-posting-feed-api` (different param schema, redundant
    with Active Jobs DB), `jobs-api14` `/v2/list` (404; general aggregator, redundant).
- **Company boards (free, no key, no anti-bot):** `greenhouse`, `lever`, `ashby`, `workable`,
  `smartrecruiters`. One source row = one company; token in search_url (Lever/Ashby tokens are
  CASE-SENSITIVE; SmartRecruiters token is the company identifier, e.g. `Almosafer`). NOTE (probed
  2026-06): GCC fintech/banks/telecoms mostly are NOT on these public-API ATSs — they use Workday/Oracle
  Taleo/custom portals (no clean public API). SmartRecruiters added Almosafer + Seera (Saudi travel group).
- **`linkedin-posts` (websearch.py, Real-Time Web Search) — NOW WORKING (2026-06):** fetches recruiter
  "we're hiring / email me your CV" LinkedIn feed posts via Google-indexed results (GET `/search?q=`,
  results at `data.organic_results[]`, 100 req/mo). Email extraction pulls recruiter emails from snippets.
  Coverage = public/indexed posts only (not the private feed); construction QA/QC posts get relevance-gated.
- **Browser/anti-bot (mostly DISABLED):** `bayt` (Cloudflare — hopeless), `linkedin` (guest search blocked),
  `company-career` (generic).
- **API keys** in `data/api_keys.csv`: `JSearch` row = the RapidAPI key, REUSED by active-jobs / linkedin-api
  / linkedin-posts (subscribe free to each API on the same RapidAPI account). `Jooble` = its own key.
- **Usage/limits** (`infra/usage.py`, KNOWN_LIMITS): JSearch 200, Active Jobs DB 50, LinkedIn API 100,
  Jooble 500/mo. Company boards unlimited.

## Matching & filtering rules
- **Relevance gate** (`domain/relevance.py`, runs in pipeline BEFORE age/dedup/score): blocks ad/redirect
  domains (jobleads, drjob*, jobrapido, whatjobs, laimoon, dubizzle, ...); applies profile Exclude Keywords
  to title; **drops construction/QA-QC titles** (civil/electrical/materials/welding/relay/HVAC/...) and
  anything with no software-QA signal (selenium/test case/api testing/sdet/jira/agile/...). Keeps bare
  "QA Engineer"/"Test Engineer"/"SDET" titles.
- **Matcher** `hybrid-v1` (`matchers/`): requirement classification (Required/Preferred/Bonus) + pure-Python
  TF-IDF semantic + location weight (SA 100 > AE 70 > QA 50 > KW 45 > BH/OM 40 > other 0.3 > unknown 0.2;
  `COUNTRY_PRIORITY`) + **learnable-gap** partial credit (Appium/TestNG quick to
  learn given Selenium/automation). Capability IMPLIES rules (Postman⇒API Testing). Priority ≥90 HIGH /
  ≥80 RECOMMENDED / ≥70 REVIEW / else IGNORE; thin/off-domain JD → LOW confidence capped ≤65.
- **Cross-source dedupe:** `jobs.dedup_key = normalize(title)|normalize(company)` (migration 0003). `jobs`
  CLI + Review Jobs collapse to best score ("also via: ..."). Exact-match only → near-dupes (Sr. vs Senior)
  still appear; user can mark them **DUPLICATE** status. (Fuzzy dedupe is on the roadmap.)
- **Recruiter email:** `jobs.contact_email` (migration 0002) parsed from JD/snippet → shown as "✉ apply to".
- **Salary intel** (`services/salary_service.py`, real-time-glassdoor-data, ~100/mo): market band for
  title+location (e.g. QA Engineer Riyadh = SAR 9,250-14,250/mo). **INFORMATIONAL ONLY — never filters or
  re-ranks a job** (low/missing salary must not hide a lead). Fetched LAZILY when a job's Details view opens
  (not per card), disk-cached 30d in `data/salary_cache.json`, usage-tracked ("Salary"), degrades to None on
  quota/error. Wired in container as `salary_service`; shown in `open_detail` (ui/views.py).

## Application statuses
FOUND (discovered) · SAVED (shortlist) · APPLIED · INTERVIEW · REJECTED · OFFER · ARCHIVED (hide) ·
DUPLICATE (same role from another source — mark to hide). History + optional rejection_reason +
append-only `application_notes` (recruiter timeline) per job; recruiter-call search via FTS5.

## Notifications (`services/notification_service.py`, config `data/notifications.csv`)
Telegram (Bot API) + Email (SMTP). Auto-alerts NEW jobs ≥ `min_score` after each discover (with #id + link).
Telegram bot set up (chat id saved). **Email disabled** — needs a Gmail APP PASSWORD (account password won't
work via SMTP); placeholder in config. `telegram-setup` discovers chat IDs (user must message the bot first).

## UI (CustomTkinter, `ui/`)
Sidebar nav: Dashboard (guidance + status tiles) · Find Jobs (source CHECKBOXES w/ live usage → search
selected + live log) · Review Jobs (cached; #id, search, min-score/country/status filters, status legend,
dedupe-collapsed cards with status dropdown / Cover Letter / Details / Open; "+ Add Job") · Recruiter Call
(FTS) · Reports & CV Gap · Interview Prep (searchable picker) · Manage Config (open/reload CSVs, Onboard from
CV, Set up Telegram). EventBus→Tk queue bridge; long work on single Worker thread (UI never blocks).

## Key design rules (don't violate)
- Config CSV = source of truth; SQLite = synced cache (re-synced each startup via ConfigService).
- Plugins self-register on import via registries; core never imports a concrete site/matcher. Add a site =
  new plugin file + a sources.csv row.
- DB migrations are authoritative (`data/migrations/NNNN_*.sql`, applied at startup); `schema.sql` is a
  pointer. Never edit a table in place — add a migration. Current: 0001 init, 0002 contact_email, 0003 dedup_key.
- Single Playwright browser (lazy, sequential); per-source failure isolation in DiscoveryPipeline (a source
  erroring → marked BLOCKED/FAILED, run continues).
- Console output must be UTF-8 safe (main._force_utf8_console); avoid fancy Unicode in log strings/nav labels.
- When adding deps, update pyproject.toml + requirements.txt.

## Status
V1 feature-complete + heavily sourced. 45 tests pass. Open items: LinkedIn-posts source (needs subscription),
fuzzy cross-source dedupe, email App Password, Kanban status tabs, more sources — see ROADMAP.md.
