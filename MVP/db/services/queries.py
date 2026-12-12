from sqlalchemy import select, func
from sqlalchemy.orm import selectinload
from db.models import System, Run, RunStep, ValidationResult, ValidationRule


def get_last_success_dates(session):
    stmt = (
        select(
            System.id,
            System.code,
            System.name,
            func.max(Run.finished_at).label("last_success_date"),
        )
        .outerjoin(Run, (Run.system_id == System.id) & (Run.status == "ok"))
        .group_by(System.id, System.code, System.name)
    )
    return session.execute(stmt).all()


def get_full_run_result(session, run_id):
    stmt = (
        select(Run)
        .options(
            selectinload(Run.steps).selectinload(RunStep.step),
            selectinload(Run.steps)
            .selectinload(RunStep.validation_results)
            .selectinload(ValidationResult.rule)
            .selectinload(ValidationRule.source),
        )
        .where(Run.run_id == run_id)
    )
    run = session.scalar(stmt)
    if run is None:
        return None

    steps = []
    for rs in sorted(run.steps, key=lambda x: x.step.ordinal):
        checks = []
        for result in rs.validation_results:
            rule = result.rule
            checks.append(
                {
                    "table": rule.source.name if rule and rule.source else None,
                    "check": rule.check_type if rule else None,
                    "expected": result.expected,
                    "actual": result.actual,
                    "status": result.status,
                    "message": result.message,
                }
            )
        steps.append(
            {
                "id": rs.step.code,
                "name": rs.step.name,
                "status": rs.status,
                "durationMs": rs.duration_ms if rs.duration_ms is not None else 0,
                "checks": checks,
            }
        )

    return {
        "runId": str(run.run_id),
        "status": run.status,
        "startedAt": run.started_at.isoformat() if run.started_at else None,
        "steps": steps,
    }