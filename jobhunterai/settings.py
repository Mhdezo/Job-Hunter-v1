"""Central application settings: filesystem paths and tunable constants.

All paths are derived from the project root so the app is relocatable. Runtime
data lives under ``data/`` and logs under ``logs/`` (both git-ignored).

`AppConfig.create_default()` is the single source of truth for where things live;
the DI container builds everything else from an `AppConfig` instance, which makes
tests trivial (point it at a tmp dir).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# Project root resolution
# ---------------------------------------------------------------------------
# settings.py lives at <root>/jobhunterai/settings.py → root is two parents up.
PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]
PACKAGE_ROOT: Path = Path(__file__).resolve().parent


# ---------------------------------------------------------------------------
# Tunable domain constants (kept here so they are easy to find / adjust)
# ---------------------------------------------------------------------------
MAX_JOB_AGE_DAYS: int = 21  # jobs older than this are ignored (spec)

# Match score → priority buckets (spec). Inclusive lower bounds.
PRIORITY_HIGH_MIN: int = 90        # 90-100 High Priority
PRIORITY_RECOMMENDED_MIN: int = 80  # 80-89 Recommended
PRIORITY_REVIEW_MIN: int = 70       # 70-79 Review
# below 70 → Ignore

# Country priority weighting for onsite GCC search (KSA > UAE > Qatar).
# Higher weight = stronger positive contribution to score.
COUNTRY_PRIORITY: dict[str, int] = {
    "SA": 100,  # Saudi Arabia (primary, onsite)
    "AE": 70,   # United Arab Emirates
    "QA": 50,   # Qatar
    # Wider GCC — included in search, but ranked below the primary three.
    "KW": 45,   # Kuwait
    "BH": 40,   # Bahrain
    "OM": 40,   # Oman
}

# Playwright constraints (spec: sequential, single browser).
MAX_BROWSER_INSTANCES: int = 1
SCRAPER_PAGE_TIMEOUT_MS: int = 30_000
SCRAPER_INTER_REQUEST_DELAY_S: float = 2.0

# JSearch (Google Jobs API) breadth. Each query = 1 RapidAPI request, so
# requests-per-run = (titles capped) x (countries) x num_pages. Free tier is
# ~200/month — tune these to balance coverage vs quota.
JSEARCH_NUM_PAGES: int = 1
JSEARCH_MAX_TITLES: int = 6
JSEARCH_RESULTS_CAP: int = 120  # safety cap on jobs kept per run

# Active Jobs DB (RapidAPI) breadth — separate quota from JSearch.
ACTIVEJOBS_MAX_TITLES: int = 5
ACTIVEJOBS_LIMIT: int = 25  # results per query
ACTIVEJOBS_RESULTS_CAP: int = 120

# Indeed (indeed12 RapidAPI) — VERY small free tier (~25 requests/month). Each
# search = 1 request; each full-JD detail fetch = 1 more. So we search a tiny,
# targeted set, drop irrelevant (construction QA/QC) hits via the relevance
# filter, then fetch full descriptions for only the top survivors per run.
INDEED_MAX_TITLES: int = 2      # titles per locality (keep tiny — quota is 25/mo)
INDEED_DETAIL_FETCHES: int = 6  # max full-JD detail calls per run (rest stay title-only)
INDEED_RESULTS_CAP: int = 40

# Config filenames (live in DATA_DIR). CSV = robust plain text, Excel-openable,
# editable in any editor, and immune to the xlsx zip-corruption we hit with openpyxl.
SKILLS_FILE: str = "skills.csv"
SOURCES_FILE: str = "sources.csv"
PROFILES_FILE: str = "search_profiles.csv"
ANSWERS_FILE: str = "answers.csv"
API_KEYS_FILE: str = "api_keys.csv"


@dataclass(frozen=True)
class AppConfig:
    """Resolved, immutable view of all application paths.

    Use :meth:`create_default` for the normal on-disk layout, or construct
    directly with a custom ``root`` (e.g. a tmp dir) in tests.
    """

    root: Path
    data_dir: Path
    cv_dir: Path
    knowledge_dir: Path
    output_dir: Path
    logs_dir: Path
    templates_dir: Path
    db_path: Path

    # Config files ----------------------------------------------------------
    skills_path: Path = field(init=False)
    sources_path: Path = field(init=False)
    profiles_path: Path = field(init=False)
    answers_path: Path = field(init=False)
    api_keys_path: Path = field(init=False)

    def __post_init__(self) -> None:
        # frozen dataclass → use object.__setattr__ to populate derived fields.
        object.__setattr__(self, "skills_path", self.data_dir / SKILLS_FILE)
        object.__setattr__(self, "sources_path", self.data_dir / SOURCES_FILE)
        object.__setattr__(self, "profiles_path", self.data_dir / PROFILES_FILE)
        object.__setattr__(self, "answers_path", self.data_dir / ANSWERS_FILE)
        object.__setattr__(self, "api_keys_path", self.data_dir / API_KEYS_FILE)

    @classmethod
    def create_default(cls, root: Path | None = None) -> AppConfig:
        """Build the standard layout rooted at the project directory."""
        base = (root or PROJECT_ROOT).resolve()
        data_dir = base / "data"
        return cls(
            root=base,
            data_dir=data_dir,
            cv_dir=data_dir / "cv",
            knowledge_dir=data_dir / "knowledge",
            output_dir=data_dir / "output",
            logs_dir=base / "logs",
            templates_dir=base / "templates",
            db_path=data_dir / "jobhunter.db",
        )

    def ensure_dirs(self) -> None:
        """Create all runtime directories if missing (idempotent)."""
        for path in (
            self.data_dir,
            self.cv_dir,
            self.knowledge_dir,
            self.output_dir,
            self.logs_dir,
            self.templates_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)
