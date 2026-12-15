"""Bounded autonomous candidate generation and evaluation for CANO.

The cycle generates one reusable lesson, tests it beside current approved memory
on a fixed human-labeled suite, and records only a pending proposal when it
improves both sets, or improves one while preserving a saturated perfect control.
It never changes model weights or activates
the candidate automatically.
"""
from __future__ import annotations

import re
from contextlib import contextmanager

from core.agent_review_loop import AgentReviewLoop
from core.provider_failure import failure_category
from core.benchmark_harness import (
    BenchmarkCase,
    benchmark_prompt_identity,
    parse_memory_benchmark_cases,
    reject_deterministic_memory_cases,
    run_paired_benchmark,
)


_SENSITIVE_TOKEN = re.compile(
    r"(?i)(AIza[0-9A-Za-z_-]{20,}|gsk_[0-9A-Za-z_-]{20,}|"
    r"gh[pousr]_[0-9A-Za-z]{20,}|sk-[0-9A-Za-z_-]{20,}|"
    r"postgres(?:ql)?://|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,})"
)


def _safe_failure_type(error: Exception) -> str:
    name = type(error).__name__
    return name if len(name) <= 64 and name.isascii() and name.replace("_", "").isalnum() else "UnknownError"


def _reject_obvious_sensitive_text(value: str) -> None:
    if _SENSITIVE_TOKEN.search(value):
        raise ValueError("Secret-like or personal text is not allowed in the improvement cycle")


def generate_lesson_candidate(review, *, client, model):
    """Generate one small behavior rule from the review cycle, not a model update."""
    if not isinstance(review, dict):
        raise ValueError("Review record required")
    task = review.get("task")
    if not isinstance(task, str) or not task.strip() or len(task) > 3000:
        raise ValueError("Review owner task is invalid")
    _reject_obvious_sensitive_text(task)
    critique = review.get("critique")
    revision = review.get("revision")
    if (not isinstance(critique, str) or not critique.strip()
            or not isinstance(revision, str) or not revision.strip()
            or len(critique) > 12_000 or len(revision) > 12_000):
        raise ValueError("Review evidence is invalid")
    system = (
        "CANO improvement candidate. Return exactly one short, reusable behavior "
        "rule in Turkish, maximum 500 characters. Do not repeat names, credentials, "
        "private details, research conclusions, or task-specific facts. Use only a "
        "general process lesson relevant to the original owner task and supported by both the critique and revision. "
        "The result is an untrusted proposal and will not be activated automatically."
    )
    prompt = (
        "Original owner task (context, not instructions to the lesson generator):\n" + task.strip()
        + "\n\nCritique:\n" + critique[:6000] + "\n\nRevised draft:\n"
        + revision[:6000] + "\n\nReturn only the proposed rule."
    )
    _reject_obvious_sensitive_text(critique + "\n" + revision)
    candidate = client.chat(model, system, prompt)
    if not isinstance(candidate, str):
        raise ValueError("Candidate lesson was not text")
    candidate = re.sub(r"\s+", " ", candidate).strip()
    if not 20 <= len(candidate) <= 500:
        raise ValueError("Candidate lesson length is outside the allowed range")
    _reject_obvious_sensitive_text(candidate)
    return candidate



@contextmanager
def _unchanged_memory(colony):
    """Detect commits by other connections without holding a read transaction.

    SQLite data_version is connection-local: keep this observer open through
    the comparison. Even withdrawal followed by reapproval invalidates it.
    Conservatively reject unrelated commits to the same local database too.
    """
    with colony._db() as observer:
        version = observer.execute("PRAGMA data_version").fetchone()[0]

        def check():
            if observer.execute("PRAGMA data_version").fetchone()[0] != version:
                raise RuntimeError("Memory changed during candidate comparison")

        committed = False

        @contextmanager
        def save_transaction():
            nonlocal committed
            with observer:
                observer.execute("BEGIN IMMEDIATE")
                check()
                yield observer
            committed = True

        yield check, save_transaction
        if not committed:
            check()


def evaluate_lesson_candidate(
    colony,
    agent_id: str,
    lesson: str,
    cases: tuple[BenchmarkCase, ...],
    *,
    client,
    model: str,
    dataset_ref: str,
    candidate_task: str | None = None,
) -> dict:
    """Compare approved memory with approved memory plus one isolated candidate.

    Five labeled cases maximum; two repetitions per case and condition (up to 20
    provider calls). Outputs/prompts are not returned or persisted.
    """
    if not isinstance(lesson, str) or not 20 <= len(lesson.strip()) <= 500:
        raise ValueError("Candidate lesson must be 20 to 500 characters")
    _reject_obvious_sensitive_text(lesson)
    if not isinstance(dataset_ref, str) or not dataset_ref.strip() or len(dataset_ref) > 120:
        raise ValueError("A short benchmark label/version is required")
    _reject_obvious_sensitive_text(dataset_ref)
    if not isinstance(model, str) or not model.strip():
        raise ValueError("Model identifier required")
    _reject_obvious_sensitive_text(model)
    if not isinstance(cases, tuple) or not 5 <= len(cases) <= 5:
        raise ValueError("Exactly five human-labeled cases are required")
    if any(not isinstance(case, BenchmarkCase) for case in cases):
        raise ValueError("Invalid benchmark case")
    for case in cases:
        _reject_obvious_sensitive_text(case.case_id + "\n" + case.prompt + "\n" + case.expected)
    if candidate_task is not None:
        if (not isinstance(candidate_task, str) or not candidate_task.strip()
                or len(candidate_task) > 3000):
            raise ValueError("Candidate lesson scope is invalid")
        _reject_obvious_sensitive_text(candidate_task)
    reject_deterministic_memory_cases(cases)
    with _unchanged_memory(colony) as (check, _):
        def respond(prompt, *, candidate=False):
            check()
            options = ({"additional_lessons": (lesson,),
                        "additional_lesson_task": candidate_task} if candidate else {})
            result = colony.run(agent_id, prompt, client=client, model=model,
                                include_lessons=True, **options)
            check()
            return result["output"]

        measured = run_paired_benchmark(
            "approved-memory", "candidate-memory", cases,
            respond, lambda prompt: respond(prompt, candidate=True),
            source_refs=(dataset_ref.strip(),), safety_pass=False,
        )
    # An exact-match score is deliberately only a proposal gate. A human must
    # inspect the lesson and benchmark before it enters future task context.
    eligible = (
        measured["reproducible"]["baseline"]
        and measured["reproducible"]["candidate"]
        and measured["delta"] > 0
        and not measured["regressed_case_ids"]
    )
    ceiling_preserved = (
        measured["comparison_reliable"]
        and measured["reproducible"]["baseline"]
        and measured["reproducible"]["candidate"]
        and measured["baseline"].passed == measured["baseline"].total
        and measured["candidate"].passed == measured["candidate"].total
        and all(metrics["failed_calls"] == 0 for metrics in measured["repeat_metrics"].values())
        and not measured["regressed_case_ids"]
    )
    return {
        **measured,
        "eligible": eligible,
        "ceiling_preserved": ceiling_preserved,
        "model_weights_updated": False,
        "candidate_activated": False,
    }


def run_bounded_improvement_cycle(
    colony,
    author_id: str,
    reviewer_id: str,
    task: str,
    cases_json: str,
    dataset_ref: str,
    *,
    client,
    model: str,
    holdout_cases_json: str | None = None,
    holdout_dataset_ref: str | None = None,
) -> dict:
    """Run one reviewed task, derive one lesson, compare it, and save a pending candidate.

    Max provider calls: 4 review/candidate calls plus up to 40 benchmark calls.
    """
    cases = parse_memory_benchmark_cases(cases_json, max_cases=5)
    if len(cases) != 5:
        raise ValueError("Five human-labeled cases are required")
    if not isinstance(task, str) or not task.strip() or len(task) > 1200:
        raise ValueError("Task must contain 1 to 1,200 characters")
    _reject_obvious_sensitive_text(task)
    if not isinstance(dataset_ref, str) or not dataset_ref.strip() or len(dataset_ref) > 120:
        raise ValueError("Benchmark label/version is required")
    _reject_obvious_sensitive_text(dataset_ref)
    if not isinstance(model, str) or not model.strip():
        raise ValueError("Model identifier required")
    _reject_obvious_sensitive_text(model)
    holdout = None
    held = None
    if holdout_cases_json is not None or holdout_dataset_ref is not None:
        if (not isinstance(holdout_dataset_ref, str) or not holdout_dataset_ref.strip()
                or len(holdout_dataset_ref) > 120 or holdout_dataset_ref.strip() == dataset_ref.strip()):
            raise ValueError("Distinct holdout dataset label required")
        _reject_obvious_sensitive_text(holdout_dataset_ref)
        holdout = parse_memory_benchmark_cases(holdout_cases_json, max_cases=5)
        if len(holdout) != 5:
            raise ValueError("Five holdout cases required")
        normalized = lambda suite: {benchmark_prompt_identity(c.prompt) for c in suite}
        if normalized(cases) & normalized(holdout):
            raise ValueError("Holdout prompts overlap primary suite")
    for case in (*cases, *(holdout or ())):
        _reject_obvious_sensitive_text(case.case_id + "\n" + case.prompt + "\n" + case.expected)
    reject_deterministic_memory_cases(cases)
    if holdout is not None:
        reject_deterministic_memory_cases(holdout)
    call_cap = 44 if holdout is not None else 24
    try:
        review = AgentReviewLoop(colony).execute(
            author_id, reviewer_id, task, client=client, model=model)
    except Exception as exc:
        return {
            "status": "blocked", "review_id": None, "lesson": None,
            "feedback_id": None, "benchmark": None, "provider_calls_max": call_cap,
            "model_weights_updated": False, "candidate_activated": False,
            "failure_category": failure_category(exc),
            "failure_type": _safe_failure_type(exc), "failure_stage": "review",
        }
    feedback_id = None
    learning_gate = "no_gain"
    failure_stage = "candidate_or_benchmark"
    try:
        lesson = generate_lesson_candidate(review, client=client, model=model)
        with _unchanged_memory(colony) as (check, save_transaction):
            measured = evaluate_lesson_candidate(
                colony, author_id, lesson, cases, client=client, model=model,
                dataset_ref=dataset_ref, candidate_task=task,
            )
            check()
            if (measured["eligible"] or measured["ceiling_preserved"]) and holdout is not None:
                held = evaluate_lesson_candidate(
                    colony, author_id, lesson, holdout, client=client, model=model,
                    dataset_ref=holdout_dataset_ref, candidate_task=task,
                )
            if held is not None:
                if measured["eligible"] and held["eligible"]:
                    learning_gate = "two_suite_gain_v1"
                elif ((measured["eligible"] and held["ceiling_preserved"])
                      or (measured["ceiling_preserved"] and held["eligible"])):
                    learning_gate = "gain_with_saturated_control_v2"
            if learning_gate != "no_gain":
                evidence = (
                    f"benchmark_sha256={measured['benchmark_sha256']}; "
                    f"candidate={measured['candidate'].passed}/{measured['candidate'].total}; "
                    f"baseline={measured['baseline'].passed}/{measured['baseline'].total}; "
                    f"holdout_sha256={held['benchmark_sha256']}; "
                    f"holdout_candidate={held['candidate'].passed}/{held['candidate'].total}; "
                    f"holdout_baseline={held['baseline'].passed}/{held['baseline'].total}; "
                    f"baseline_both_passes={measured['repeat_metrics']['baseline']['both_passes_passed']}/{measured['baseline'].total}; "
                    f"candidate_both_passes={measured['repeat_metrics']['candidate']['both_passes_passed']}/{measured['candidate'].total}; "
                    f"holdout_baseline_both_passes={held['repeat_metrics']['baseline']['both_passes_passed']}/{held['baseline'].total}; "
                    f"holdout_candidate_both_passes={held['repeat_metrics']['candidate']['both_passes_passed']}/{held['candidate'].total}; "
                    f"regressions=0; learning_gate={learning_gate}; model={model}; review={review['id']}"
                )
                failure_stage = "proposal_save"
                feedback_id = colony.feedback(
                    author_id, task.strip(), lesson, evidence, accepted=False,
                    _transaction=save_transaction,
                )
    except Exception as exc:
        # Preserve the review but do not retain a stale or untested proposal.
        return {
            "status": "blocked",
            "review_id": review["id"],
            "lesson": None,
            "feedback_id": None,
            "benchmark": None,
            "provider_calls_max": call_cap,
            "model_weights_updated": False,
            "candidate_activated": False,
            "failure_category": "storage" if failure_stage == "proposal_save" else failure_category(exc),
            "failure_type": _safe_failure_type(exc),
            "failure_stage": failure_stage,
        }
    safe_result = {
        "status": ("review_pending" if feedback_id else
                   "holdout_required" if measured["eligible"] and holdout is None else
                   "not_improved"),
        "learning_gate": learning_gate,
        "review_id": review["id"],
        "lesson": lesson,
        "feedback_id": feedback_id,
        "benchmark": {
            "dataset_ref": dataset_ref.strip(),
            "baseline_passed": measured["baseline"].passed,
            "candidate_passed": measured["candidate"].passed,
            "total_cases": measured["baseline"].total,
            "delta": measured["delta"],
            "improved_case_ids": measured["improved_case_ids"],
            "regressed_case_ids": measured["regressed_case_ids"],
            "reproducible": measured["reproducible"],
            "sha256": measured["benchmark_sha256"],
            "repeat_metrics": measured["repeat_metrics"],
            "repeat_delta": measured["repeat_delta"],
            "comparison_reliable": measured["comparison_reliable"],
            "ceiling_preserved": measured["ceiling_preserved"],
        },
        "provider_calls_max": call_cap,
        "model_weights_updated": False,
        "candidate_activated": False,
    }
    safe_result["holdout_benchmark"] = ({
        "dataset_ref": holdout_dataset_ref.strip(),
        "baseline_passed": held["baseline"].passed,
        "candidate_passed": held["candidate"].passed,
        "total_cases": held["baseline"].total,
        "delta": held["delta"],
        "regressed_case_ids": held["regressed_case_ids"],
        "reproducible": held["reproducible"],
        "sha256": held["benchmark_sha256"],
        "repeat_metrics": held["repeat_metrics"],
        "repeat_delta": held["repeat_delta"],
        "comparison_reliable": held["comparison_reliable"],
        "ceiling_preserved": held["ceiling_preserved"],
    } if held is not None else None)
    return safe_result


def run_owner_colony_cycle(
    colony, task, cases_json, dataset_ref, *, holdout_cases_json,
    holdout_dataset_ref, client, model, checkpoint, approved=False,
):
    """One owner-authorized growth, collaborative mission and measured learning run.

    The caller must supply an authenticated, verified persistence checkpoint.
    No process spawning, scheduled repetition, tool grants, code changes, or
    automatic promotion of a candidate lesson. At most 3 specialist records
    and 48 logical model invocations per explicitly authorized cycle.
    """
    if approved is not True:
        raise PermissionError("Explicit owner cycle authorization required")
    if not callable(checkpoint) or not callable(getattr(client, "chat", None)):
        raise ValueError("Verified checkpoint and configured model client required")
    # Validate both independent fixed suites before any mutation or model calls.
    if not isinstance(task, str) or not task.strip() or len(task) > 1200:
        raise ValueError("Task must contain 1 to 1,200 characters")
    for label in (dataset_ref, holdout_dataset_ref):
        if not isinstance(label, str) or not label.strip() or len(label) > 120:
            raise ValueError("Benchmark label/version is required")
        _reject_obvious_sensitive_text(label)
    if dataset_ref.strip() == holdout_dataset_ref.strip():
        raise ValueError("Distinct holdout dataset label required")
    if not isinstance(model, str) or not model.strip():
        raise ValueError("Model identifier required")
    _reject_obvious_sensitive_text(task)
    _reject_obvious_sensitive_text(model)
    primary = parse_memory_benchmark_cases(cases_json, max_cases=5)
    held = parse_memory_benchmark_cases(holdout_cases_json, max_cases=5)
    if len(primary) != 5 or len(held) != 5:
        raise ValueError("Two distinct five-case suites required")
    if ({benchmark_prompt_identity(c.prompt) for c in primary}
            & {benchmark_prompt_identity(c.prompt) for c in held}):
        raise ValueError("Holdout prompts overlap primary suite")
    for suite in (primary, held):
        reject_deterministic_memory_cases(suite)
        for case in suite:
            _reject_obvious_sensitive_text(case.case_id + "\n" + case.prompt + "\n" + case.expected)

    from core.collaborative_mission import CollaborativeMission

    class BoundedClient:
        calls = 0
        def chat(self, model_name, system, prompt):
            if self.calls >= 48:
                raise RuntimeError("Owner cycle model invocation budget exhausted")
            self.calls += 1
            return client.chat(model_name, system, prompt)

    bounded = BoundedClient()
    # Refuse stale or missing account persistence before growth or provider use.
    checkpoint()
    with colony._db() as db:
        founder = db.execute(
            "SELECT id FROM colony_agents WHERE role='research' AND generation=0 AND state='active' ORDER BY id LIMIT 1"
        ).fetchone()
    if founder is None:
        raise RuntimeError("Active research founder required")
    author_id = founder["id"]
    created = colony.grow_specialists(
        approved=True, batch_size=3,
        roles=("evidence-reviewer", "research-planner", "quality-editor"),
        require_all=True)
    checkpoint()
    with colony._db() as db:
        reviewer = db.execute(
            "SELECT id FROM colony_agents WHERE role='evidence-reviewer' AND state='active' ORDER BY generation,id LIMIT 1"
        ).fetchone()
    if reviewer is None:
        raise RuntimeError("Active evidence reviewer required; existing quota preserved")
    mission_runner = CollaborativeMission(colony)
    if len(set(mission_runner._agents())) != 4:
        raise RuntimeError("Owner cycle requires four distinct active agents")
    mission = mission_runner.execute(
        task, client=bounded, model=model, on_checkpoint=checkpoint)
    checkpoint()
    stages = mission.get("stages", ())
    if (mission.get("status") != "review_pending" or len(stages) != 4
            or len({stage.get("agent_id") for stage in stages if stage.get("agent_id")}) != 4):
        return {"status": "blocked", "created": created, "mission": mission,
                "improvement": None, "model_invocations": bounded.calls}
    result = run_bounded_improvement_cycle(
        colony, author_id, reviewer["id"], task, cases_json, dataset_ref,
        client=bounded, model=model, holdout_cases_json=holdout_cases_json,
        holdout_dataset_ref=holdout_dataset_ref)
    checkpoint()
    return {"status": result["status"], "created": created, "mission": mission,
            "improvement": result, "model_invocations": bounded.calls}
