# JobHunterAI — Roadmap

Future enhancements, parked here so we don't lose them. (Done items live in
git history / CLAUDE.md.) Roughly priority-ordered within each section.

## Near-term ideas
- **Status workflow polish** — Kanban-style tabs (Found / Saved / Applied / Interview / Offer /
  Rejected / Archived) instead of a single list + status dropdown.
- **More relevance tuning** — learn from what the user marks Rejected to auto-down-rank similar jobs.
- **De-dupe across re-runs** — merge near-identical titles ("Senior QA" vs "Sr. QA") with fuzzy match.
- **Per-source job counts** in the Find Jobs panel (show how many each source returned last run).
- **Saved searches / multiple active profiles** running in one discover.
- **Daily auto-discover** on a schedule (Windows Task Scheduler) + morning Telegram digest.

## Notifications
- Per-channel recipient lists (multiple Telegram users / multiple emails) editable from the UI.
- Digest mode (one summary message) vs per-job alerts; quiet hours.
- WhatsApp / Slack channels.

## Known gaps / not working yet
- ~~LinkedIn recruiter POSTS~~ DONE (2026-06) — `websearch.py` + Real-Time Web Search live (100/mo).
  Recruiter email only captured when it's in the indexed snippet (often it isn't → URL-only is fine).
- **Email notifications**: needs a Gmail App Password (account password fails SMTP).
- **Fuzzy cross-source dedupe**: current dedupe is exact title|company; near-dupes ("Sr." vs
  "Senior", different company spellings) still show — user marks them DUPLICATE for now.

## Intelligence / next APIs to wire (subscribed, probed 2026-06 — see memory)
- **Glassdoor interview questions** (`glassdoor-real-time`, 200/mo) → Interview Prep. Needs endpoint
  discovery first: `/companies/search?query=` returns null; find the working company-search + interview
  list/detail flow before wiring.
- **Salary**: prefer a posting's OWN published salary band when present (Indeed/JSearch sometimes have it);
  fall back to the Glassdoor market estimate (already wired). Optionally add a salary line to reports.
- **LinkedIn company enrichment** (`linkedin-data-api`, `get-company-by-domain`) — enrich job cards with
  company size/industry/logo. Low priority.
- More free GCC-relevant job APIs worth evaluating: **Careerjet** (free affiliate key, decent Gulf
  coverage), Adzuna (weak Gulf). NOT worth it (probed): linkedin-jobs-api2 (5/mo), NaukriGulf (6/mo,
  broken endpoints), job-posting-feed-api (redundant w/ Active Jobs DB), jobs-api14 (redundant), Seek (AU/NZ).

## Scheduling (recommended cadence)
- Add a **scheduled auto-discover** (Windows Task Scheduler) running **once a day, early morning** (e.g. 7am)
  + a Telegram digest. Twice/day only if quota allows — the tight free tiers (Active Jobs DB 50/mo,
  LinkedIn API 100/mo, Indeed 25/mo) are the real limit, not freshness. See cadence note below.

## Sources
- ~~SmartRecruiters~~ DONE (2026-06; added Almosafer + Seera). Recruitee/Teamtailor/Workday-cxs scrapers next.
- **GCC enterprise ATSs** — Workday (`/wday/cxs/{tenant}/{site}/jobs` POST) + Oracle Taleo/Cloud Recruiting
  for banks/telecoms (STC, Mobily, Aramco, banks). Per-tenant host/site — needs a discovery step.
- Watch specific companies' boards and alert on any new QA role.
- Bayt/GulfTalent via headful session if a reliable path emerges.
- Extra free job APIs: Careerjet (free affiliate key, good GCC coverage), Indeed/Glassdoor via RapidAPI
  (free tier, reuse JSearch key), Adzuna (weak Gulf coverage).

## Matching & AI
- Optional MiniLM-ONNX embedding backend for better semantic matching (behind EmbeddingBackend).
- Optional LLM matcher/cover-letter (Claude/OpenAI/Ollama) — opt-in, keyed.
- AI CV optimization: suggest CV edits per target role.

## Product / "help other people" (future)
- First-run onboarding wizard: upload CV → auto-fill profile → guided API-key setup with signup links
  (RapidAPI, Telegram BotFather) and "test connection" buttons.
- Multi-user: each user has their own profile, keys, CV, and DB.
- Package as a one-click Windows installer (PyInstaller) so non-technical users can run it.
- Settings UI for all knobs (currently in settings.py / CSVs).

## Tech debt / hardening
- Cross-source fuzzy de-dupe (current dedupe is exact title|company).
- Background scheduled runs without blocking the UI worker.
- Retry/backoff + per-API rate-limit config (currently fixed delays).
- More unit tests for scraper response parsing (recorded fixtures per provider).
