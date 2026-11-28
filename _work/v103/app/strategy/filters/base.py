"""Common filter result contract."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Tuple

from ..enums import EvidenceOutcome, RejectionReason, Requirement
from ..models import Evidence


@dataclass(frozen=True)
class FilterOutcome:
    passed: bool
    evidence: Tuple[Evidence, ...] = ()
    reasons: Tuple[RejectionReason, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "evidence", tuple(self.evidence))
        object.__setattr__(self, "reasons", tuple(dict.fromkeys(self.reasons)))


def ok(*evidence: Evidence) -> FilterOutcome:
    return FilterOutcome(True, tuple(evidence), ())


def fail(reason: RejectionReason, evidence: Iterable[Evidence] = (),
         detail: str = "") -> FilterOutcome:
    items = list(evidence)
    if detail:
        items.append(Evidence(reason.value, Requirement.MANDATORY,
                              EvidenceOutcome.FAILED, detail))
    return FilterOutcome(False, tuple(items), (reason,))


def merge(outcomes: Iterable[FilterOutcome]) -> FilterOutcome:
    evidence = []
    reasons = []
    passed = True
    for outcome in outcomes:
        evidence.extend(outcome.evidence)
        reasons.extend(outcome.reasons)
        passed = passed and outcome.passed
    return FilterOutcome(passed, tuple(evidence), tuple(dict.fromkeys(reasons)))
