from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from db.models import Run, RunStep, ValidationResult


def refresh_step_status(session, step):
    results = session.scalars(
        select(ValidationResult).where(ValidationResult.run_step_id == step.id)
    ).all()
    if not results:
        return step.status
    statuses = {r.status for r in results}
    if "missing" in statuses:
        step.status = "crashed"
    elif "error" in statuses:
        step.status = "error"
    elif statuses == {"ok"}:
        step.status = "ok"
    if step.status != "running":
        step.finished_at = datetime.now(timezone.utc)
        if step.started_at:
            step.duration_ms = max(
                0, int((step.finished_at - step.started_at).total_seconds() * 1000)
            )
    return step.status


def refresh_run_status(session, run):
    steps = session.scalars(
        select(RunStep)
        .options(selectinload(RunStep.step))
        .where(RunStep.run_id == run.run_id)
    ).all()
    steps.sort(key=lambda x: x.step.ordinal)
    failed = [x.step.ordinal for x in steps if x.status in {"error", "crashed"}]
    if failed:
        for item in steps:
            if (
                item.step.ordinal > min(failed)
                and item.status == "running"
                and item.started_at is None
            ):
                item.status = "skipped"
                item.finished_at = datetime.now(timezone.utc)
    statuses = [x.status for x in steps]
    if "crashed" in statuses:
        run.status = "crashed"
    elif "error" in statuses:
        run.status = "error"
    elif "running" in statuses:
        run.status = "running"
    elif statuses and all(x in {"ok", "skipped"} for x in statuses):
        run.status = "ok" if "ok" in statuses else "skipped"
    else:
        run.status = "running"
    run.finished_at = None if run.status == "running" else datetime.now(timezone.utc)
    return run.status


def refresh_run(session, run_id):
    run = session.scalar(
        select(Run).options(selectinload(Run.steps)).where(Run.run_id == run_id)
    )
    if run is None:
        raise ValueError(f"Run {run_id} not found")
    for step in run.steps:
        refresh_step_status(session, step)
    refresh_run_status(session, run)
    return run