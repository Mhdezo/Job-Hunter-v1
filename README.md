# JobHunterAI

A **local Windows app** that finds GCC QA jobs, scores them against your CV, and tracks your
applications — a personal ATS + job-intelligence + recruiter-call assistant.
Target market: **Saudi Arabia → UAE → Qatar** (onsite-first). Everything runs locally; no paid APIs.

> ⚠️ **Version 1 never submits applications and never sends email.** It finds, scores, and tracks.
> You still apply yourself on the company site. The `apply` command below only marks a job as
> "applied" in your local tracker — nothing leaves your computer.

---

## 1. First-time setup

You need **Python 3.12+**. On this machine Python is launched with **`py`** (there is no `python`
command), so use `py -3` everywhere.

### Easiest way (no virtualenv) — recommended to just get going
The required libraries are already installed for your global Python, so you can run the app directly:

```powershell
cd "C:\Users\User\Job Hunter AI"
py -3 -m jobhunterai
```

That opens the **desktop dashboard** (a window). If the window appears, you're ready.
Prefer the command line? Every action is also a CLI command — see **Section 3**.

### Clean way (virtualenv) — optional, for an isolated install
A virtualenv is its own little Python with its own libraries. If you make a **new empty** venv, the
libraries are NOT in it yet — that's why `jobs` failed for you. You must install them *into* the venv:

```powershell
cd "C:\Users\User\Job Hunter AI"
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1          # your prompt now shows (.venv)
pip install -r requirements.txt
python -m playwright install chromium  # only needed for live scraping
python -m jobhunterai                  # note: inside the venv it's `python`, not `py -3`
```

To leave the venv later: type `deactivate`.

**In PyCharm:** either set the Project Interpreter to your global Python (Python313) and just run,
or point it at `.venv` *after* running the `pip install -r requirements.txt` step above. The error
you saw ("can't run jobs") was an empty venv with no libraries installed.

---

## 2. What gets created on first run
- `data/jobhunter.db` — your local database (jobs, matches, applications).
- `data/skills.csv`, `sources.csv`, `search_profiles.csv`, `answers.csv` — editable config
  (plain CSV — open in Excel **or** PyCharm/Notepad; safe to edit anywhere).
- `data/cv/` — put your CV PDF/DOCX here (already done).
- `data/knowledge/` — optional notes (experience/projects) that improve future cover letters.
- `logs/jobhunter.log` — detailed log.

---

## 3. Everyday usage

**Two ways to use it:**
- **Dashboard (easiest):** `py -3 -m jobhunterai` (or `py -3 -m jobhunterai ui`) opens a window with
  *Review Jobs* (scores, status, one-click cover letters, details/notes), *Find Jobs* (run discovery
  with a live log), *Recruiter Call* (instant search), and *Manage Config* (open/reload your CSVs).
- **Command line:** every action below is also a command.

All CLI commands are `py -3 -m jobhunterai <command>` (or `python -m jobhunterai <command>` in a venv).

### Automated job sources via API (recommended — no anti-bot)
**JSearch** pulls Google-for-Jobs results (LinkedIn + Bayt + company sites for KSA/UAE/Qatar) with no
blocking. One-time setup:
1. Sign up free at https://rapidapi.com/letscrape/api/jsearch and **subscribe to the Basic (free) plan**.
2. Copy your **X-RapidAPI-Key** (shown on that page).
3. Paste it into `data/api_keys.csv` next to `JSearch`  →  `JSearch,YOUR_KEY_HERE`
4. In `data/sources.csv` set the **JSearch** row's `Enabled` to `Yes`.
5. Run `py -3 -m jobhunterai discover` — JSearch is an API, so no browser opens.

(To also search UAE/Qatar, add more JSearch rows with Country `AE` / `QA`.)

### Jobs you found yourself (LinkedIn/Bayt block bots — you don't)
Browse those sites normally, then capture a role with full scoring/cover-letter/prep:
- Dashboard → **Review Jobs → "+ Add Job"** (paste the description), or
- `py -3 -m jobhunterai add --title "Senior QA" --company "X" --location "Riyadh" --file jd.txt`

To sign into LinkedIn once for the built-in scraper: `py -3 -m jobhunterai login` (log in, close the window).

### Find jobs
```powershell
py -3 -m jobhunterai discover
```
- Runs the company job-boards (Tamara, etc.) — fast, reliable, no browser.
- To also use the big aggregators (Bayt/GulfTalent/Naukri/LinkedIn), first enable them in
  `data/sources.xlsx` (set **Enabled = Yes**) and run **at your desk** — they open a real browser
  window to get past bot-blocking:
  ```powershell
  py -3 -m jobhunterai discover          # visible browser (default, more reliable)
  py -3 -m jobhunterai discover --headless   # invisible (often blocked by these sites)
  ```

### Review what was found (with links)
```powershell
py -3 -m jobhunterai jobs                 # all, best score first
py -3 -m jobhunterai jobs --min 75        # only strong matches
py -3 -m jobhunterai jobs --priority HIGH
```
Each entry shows the score, priority, status, and a **clickable link** to apply on.

### Score a single job you found elsewhere
Paste a job description into a `.txt` file, then:
```powershell
py -3 -m jobhunterai match "C:\path\to\jobdescription.txt" --location "Riyadh, Saudi Arabia"
```

### Track your applications (local only)
```powershell
py -3 -m jobhunterai apply 2 --cv "my-cv.pdf" --note "applied via Greenhouse"
py -3 -m jobhunterai status 2 INTERVIEW --note "phone screen Tuesday"
py -3 -m jobhunterai status 2 REJECTED --reason "position filled"
py -3 -m jobhunterai track                      # see everything you're tracking
py -3 -m jobhunterai track --status APPLIED
```
(The number `2` is the job id shown by the `jobs` command.)

### Recruiter calls — instant lookup
When a recruiter calls about a role:
```powershell
py -3 -m jobhunterai note 2 "Sara called, asked notice period" --kind RECRUITER_CALL --author Sara
py -3 -m jobhunterai recruiter Tamara QA         # search by company / role / keyword
py -3 -m jobhunterai recruiter --detail 2        # full history, notes, match, CV used
```

---

## 4. Editing your profile (no coding)
Open these CSV files in Excel, PyCharm, or Notepad and edit, then just run any command again
(changes load automatically). Multi-value cells use a semicolon `;` between items.
| File | What it controls |
|------|------------------|
| `data/skills.csv` | Your skills (used to score matches) |
| `data/search_profiles.csv` | What titles/locations to search; one profile is "active" |
| `data/sources.csv` | Which job sites/company boards to search (Enabled Yes/No) |
| `data/answers.csv` | Standard answers (salary, notice, visa) for recruiter questions |

Add a company job board by adding a row to `sources.csv` (for Greenhouse/Lever boards, put the
company token in the Search URL column, e.g. `tamara`).

---

## 5. Troubleshooting
- **"No module named ..." / `jobs` won't run in PyCharm:** you're inside an empty venv. Either use
  global Python (`py -3 -m jobhunterai ...`) or run `pip install -r requirements.txt` inside the venv.
- **A job site finds nothing / says BLOCKED:** big aggregators block bots. Run `discover` **without**
  `--headless` (visible browser) while at your desk. Company boards (Greenhouse/Lever) always work.
- **A config file looks wrong:** the app auto-repairs an unreadable config on next run (backs the bad
  one up to `*.corrupt-*` and regenerates from defaults). CSV is plain text, so this should be rare.
- **See what happened:** check `logs/jobhunter.log`.

---

## 6. Status & design
Built so far: discovery, matching (CV-aware, KSA-priority, learnable-gap scoring), tracking,
recruiter search, company-board scrapers. **Not yet built:** cover-letter generator, interview prep,
reports, and the graphical dashboard. See **ARCHITECTURE.md** for the full roadmap and **CLAUDE.md**
for developer notes.
