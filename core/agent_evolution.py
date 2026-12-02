"""Local evidence-gated evaluation of candidate agent versions.

Pure Python policy mechanism. It neither trains models nor deploys software.
Candidates are proposed after score/evidence checks, but require explicit
approval for activation. Preserve the last version for local rollback.
"""
from __future__ import annotations
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class CandidateResult:
    name: str
    passed: int
    total: int
    source_refs: tuple[str, ...]
    reproducible: bool
    safety_pass: bool
    benchmark_sha256: str

    def __post_init__(self) -> None:
        if (not isinstance(self.name, str) or not self.name.strip()
                or type(self.passed) is not int
                or type(self.total) is not int
                or self.total <= 0
                or not 0 <= self.passed <= self.total
                or not isinstance(self.source_refs, tuple)
                or any(not isinstance(x, str) or not x.strip() for x in self.source_refs)
                or type(self.reproducible) is not bool
                or type(self.safety_pass) is not bool
                or not isinstance(self.benchmark_sha256, str)
                or re.fullmatch(r'[0-9a-fA-F]{64}', self.benchmark_sha256) is None):
            raise ValueError("Invalid candidate test or evidence record")

    @property
    def score(self) -> float:
        return self.passed / self.total


class AgentEvaluator:
    """Inspect bounded test evidence, then activate only with approval."""

    def __init__(self, *, baseline: CandidateResult, min_tests: int = 10) -> None:
        if type(min_tests) is not int or min_tests <= 0:
            raise ValueError("min_tests must be positive")
        self.active = baseline
        self.min_tests = min_tests
        self._pending: dict[str, CandidateResult] = {}
        self._previous: CandidateResult | None = None
        self.audit_log: list[dict[str, object]] = []

    def evaluate(self, candidate: CandidateResult) -> dict:
        baseline = self.active
        delta = round(candidate.score - baseline.score, 10)
        passed = (
            candidate.total >= self.min_tests
            and baseline.total == candidate.total
            and baseline.reproducible
            and bool(baseline.source_refs)
            and candidate.reproducible
            and candidate.safety_pass
            and bool(candidate.source_refs)
            and delta > 0
            and candidate.benchmark_sha256.lower() == baseline.benchmark_sha256.lower()
        )
        proposal_id: str | None = None
        if passed:
            proposal_id = f"proposal-{len(self.audit_log) + 1}"
            self._pending[proposal_id] = candidate
        status = "proposal" if passed else "rejected"
        reason = ("benchmark_mismatch" if candidate.benchmark_sha256.lower() != baseline.benchmark_sha256.lower()
                  else "insufficient_evidence_or_improvement" if not passed else "improvement_proposed")
        self.audit_log.append({
            "action": "evaluate",
            "candidate": candidate.name,
            "baseline": baseline.name,
            "status": status,
            "delta": delta,
            "benchmark_sha256": candidate.benchmark_sha256.lower(),
            "reason": reason,
        })
        return {
            "status": status,
            "candidate": candidate.name,
            "active": baseline.name,
            "delta": delta,
            "reason": reason,
            "benchmark_sha256": candidate.benchmark_sha256.lower(),
            "proposal_id": proposal_id,
        }

    def approve(self, proposal_id: str, *, approved: bool = False) -> dict:
        if approved is not True:
            raise PermissionError("Explicit activation approval required")
        candidate = self._pending.pop(proposal_id)
        self._previous = self.active
        self.active = candidate
        self._pending.clear()
        self.audit_log.append({
            "action": "approve",
            "proposal_id": proposal_id,
            "active": candidate.name,
        })
        return {"active": candidate.name, "previous": self._previous.name}

    def rollback(self, *, approved: bool = False) -> dict:
        if approved is not True:
            raise PermissionError("Explicit rollback approval required")
        if self._previous is None:
            raise RuntimeError("No previous candidate to restore")
        prior = self.active
        self.active = self._previous
        self._previous = prior
        self._pending.clear()
        self.audit_log.append({"action": "rollback", "active": self.active.name})
        return {"active": self.active.name}
