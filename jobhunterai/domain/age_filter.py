"""Job age policy.

  * Known posting date older than MAX_JOB_AGE_DAYS  -> SKIP_OLD (ignore).
  * Known posting date within the window            -> PROCESS.
  * Unknown posting date                            -> PROCESS_ONCE.

The "process once" guarantee for unknown-date jobs is enforced together with
the JobRepository ``processed`` flag (a job seen again that is already processed
is not reprocessed).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum

from jobhunterai.domain.enums import DateStatus
from jobhunterai.domain.models import NormalizedJob
from jobhunterai.settings import MAX_JOB_AGE_DAYS


class AgeDecision(str, Enum):
    PROCESS = "PROCESS"
    PROCESS_ONCE = "PROCESS_ONCE"
    SKIP_OLD = "SKIP_OLD"


@dataclass(frozen=True)
class AgeResult:
    decision: AgeDecision
    age_days: int | None


class AgeFilter:
    def __init__(self, max_age_days: int = MAX_JOB_AGE_DAYS) -> None:
        self._max_age = max_age_days

    def evaluate(self, job: NormalizedJob, today: date | None = None) -> AgeResult:
        today = today or date.today()
        if job.date_status == DateStatus.UNKNOWN or job.posting_date is None:
            return AgeResult(AgeDecision.PROCESS_ONCE, None)
        age_days = (today - job.posting_date).days
        if age_days > self._max_age:
            return AgeResult(AgeDecision.SKIP_OLD, age_days)
        return AgeResult(AgeDecision.PROCESS, max(0, age_days))
