"""Reads for jobs: the names that a concern's and a job's box offer as they are typed, and which
jobs have a word that nobody knows (docs/rules/names.md)."""

from apps.core.ready_names import names_offered
from apps.core.used_names import names_to_check, names_used
from apps.jobs.models import Concern, JobCardStatus, JobLine
from apps.jobs.ready_names import READY_CONCERNS, READY_JOBS, WORDS_KNOWN


def concerns_offered(workshop, typed):
    """The concerns that fit what was typed: this workshop's own, then the ready list's (NAME-3)."""
    return names_offered(typed, _used(Concern.objects.for_workshop(workshop)), READY_CONCERNS)


def jobs_offered(workshop, typed):
    """The jobs that fit what was typed, the same way."""
    return names_offered(typed, _used(JobLine.objects.for_workshop(workshop)), READY_JOBS)


def jobs_to_check(workshop, jobs):
    """Which of these jobs have a word that nobody knows, for their mark, Check spelling
    (NAME-20)."""
    return names_to_check(
        jobs, WORDS_KNOWN, _that_count(JobLine.objects.for_workshop(workshop)), "text"
    )


def _used(rows):
    """The words of these rows that stand on two job cards or more (NAME-2): a card has the same
    words once (JOB-37)."""
    return names_used(_that_count(rows), "text", "job_card__admitted_date")


def _that_count(rows):
    """A cancelled card was made by mistake, so its words do not count (NAME-5)."""
    return rows.exclude(job_card__status=JobCardStatus.CANCELLED)
