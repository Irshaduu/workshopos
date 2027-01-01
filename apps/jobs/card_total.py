"""What the jobs of a job card come to (docs/rules/job-card.md, ADR-0051): the labour charge under
them, which its bill takes (JOB-74), and at the card's foot the total for the call with the customer
(JOB-76). It adds up the jobs it is given, saved or as a person types them, and reads nothing."""

from dataclasses import dataclass
from decimal import Decimal

NO_MONEY = Decimal("0")


@dataclass(frozen=True)
class JobNow:
    """One job as its row stands now, saved or typed: done or for later, never both (JOB-75), and
    its amount, None while it is not priced yet (JOB-73)."""

    done: bool
    later: bool
    amount: Decimal | None

    def typed_again(self, again, *, may_tick=True):
        """This job once its words are typed a second time, because a card has a job once: a tick
        ticks it, unless it is for later, and an amount goes to one that has none (JOB-37, JOB-80).
        The save refuses another amount than its own, so here it keeps its own. Who saves it asks
        here, and who adds up what is typed (JOB-76)."""
        return JobNow(
            done=self.done or (again.done and may_tick and not self.later),
            later=self.later,
            amount=again.amount if self.amount is None else self.amount,
        )


@dataclass(frozen=True)
class CardTotal:
    """The sums of a card. `jobs` is every job that is not for later, done or not yet, because the
    customer hears one figure for all of it; `labour` only what was done, because a bill charges
    nothing else. The parts join them in Phase 6."""

    jobs: Decimal
    jobs_count: int
    later_count: int
    labour: Decimal
    done_count: int
    #: How many of the jobs have no amount yet, so the total is too low.
    not_priced: int

    @classmethod
    def of(cls, jobs):
        jobs = list(jobs)
        wanted = [job for job in jobs if not job.later]
        done = [job for job in wanted if job.done]
        return cls(
            jobs=_sum_of(wanted),
            jobs_count=len(wanted),
            later_count=len(jobs) - len(wanted),
            labour=_sum_of(done),
            done_count=len(done),
            not_priced=sum(1 for job in wanted if job.amount is None),
        )

    @property
    def total(self):
        """The figure for the call with the customer: the jobs today, and the parts with them
        (Phase 6)."""
        return self.jobs

    @property
    def is_empty(self):
        """A card with no job has nothing to add up, so its foot shows nothing (JOB-76)."""
        return not (self.jobs_count or self.later_count)


def _sum_of(jobs):
    return sum((job.amount for job in jobs if job.amount is not None), NO_MONEY)
