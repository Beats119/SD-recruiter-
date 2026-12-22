"""Hiring workflow operations kept separate from HTTP routes."""

from __future__ import annotations

from datetime import UTC, datetime

from ..extensions import db
from ..models import CANDIDATE_STAGES, DEMO_OUTCOMES, Candidate, Demo, utc_now
from .notifications import queue_demo_invite


class WorkflowError(ValueError):
    """Raised when a requested hiring transition is invalid."""


def append_note(candidate: Candidate, note: str) -> None:
    note = note.strip()
    if not note:
        return
    timestamp = utc_now().strftime("%d %b %Y %H:%M UTC")
    entry = f"[{timestamp}] {note}"
    candidate.notes = f"{candidate.notes}\n\n{entry}" if candidate.notes else entry
    candidate.updated_at = utc_now()


def change_stage(candidate: Candidate, stage: str, note: str = "") -> Candidate:
    if stage not in CANDIDATE_STAGES:
        raise WorkflowError("Unknown candidate stage.")
    candidate.stage = stage
    candidate.updated_at = utc_now()
    append_note(candidate, note)
    db.session.commit()
    return candidate


def schedule_demo(
    candidate: Candidate, scheduled_for: datetime, mode: str, details: str = ""
) -> Demo:
    if scheduled_for.tzinfo is None:
        raise WorkflowError("Demo time must include the school timezone.")
    demo = Demo(
        candidate=candidate,
        scheduled_for=scheduled_for.astimezone(UTC),
        mode=mode,
        details=details.strip(),
        status="scheduled",
    )
    candidate.stage = "demo_invited"
    candidate.updated_at = utc_now()
    db.session.add(demo)
    try:
        db.session.flush()  # Assign demo ID for the invite idempotency key.
        # Applicant invite shares the transaction: a queueing failure
        # rolls the demo back rather than inviting nobody silently.
        queue_demo_invite(candidate, demo)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return demo


def record_demo_outcome(demo: Demo, outcome: str, feedback: str = "") -> Demo:
    if outcome not in DEMO_OUTCOMES:
        raise WorkflowError("Unknown demo outcome.")

    demo.outcome = outcome
    demo.feedback = feedback.strip()
    demo.updated_at = utc_now()
    candidate = demo.candidate

    if outcome in {"completed", "selected", "not_selected"}:
        demo.status = "completed"
    elif outcome == "no_show":
        demo.status = "no_show"
    else:
        demo.status = "cancelled"

    candidate.stage = {
        "completed": "demo_completed",
        "selected": "selected",
        "not_selected": "not_selected",
        "no_show": "demo_invited",
        "cancelled": "under_review",
    }[outcome]
    candidate.updated_at = utc_now()
    db.session.commit()
    return demo
