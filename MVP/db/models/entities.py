import uuid
from datetime import datetime, timezone
from sqlalchemy import (Boolean, CheckConstraint, DateTime, ForeignKey, Index,
    Integer, BigInteger, String, Text, UniqueConstraint, func, Uuid, JSON)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database.models.base import Base

JSON_TYPE = JSON().with_variant(JSONB, "postgresql")

class System(Base):
    __tablename__ = "systems"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(100), unique=True)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    source_tables: Mapped[list["SourceTable"]] = relationship(back_populates="system")
    runs: Mapped[list["Run"]] = relationship(back_populates="system")

class StepDict(Base):
    __tablename__ = "steps_dict"
    __table_args__ = (UniqueConstraint("ordinal", name="uq_steps_dict_ordinal"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(100), unique=True)
    name: Mapped[str] = mapped_column(String(255))
    ordinal: Mapped[int] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    run_steps: Mapped[list["RunStep"]] = relationship(back_populates="step")

class SourceTable(Base):
    __tablename__ = "source_tables"
    __table_args__ = (CheckConstraint("kind IN ('table','file')", name="ck_source_kind"),
                      Index("ix_source_system_name", "system_id", "name"))
    id: Mapped[int] = mapped_column(primary_key=True)
    system_id: Mapped[int | None] = mapped_column(ForeignKey("systems.id", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(20))
    file_pattern: Mapped[str | None] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    system: Mapped["System | None"] = relationship(back_populates="source_tables")
    rules: Mapped[list["ValidationRule"]] = relationship(back_populates="source", cascade="all, delete-orphan")

class ValidationRule(Base):
    __tablename__ = "validation_rules"
    __table_args__ = (
        CheckConstraint("severity IN ('high','medium')", name="ck_rule_severity"),
        CheckConstraint("rule_status IN ('approved','hypothesis','rejected')", name="ck_rule_status"),
        Index("ix_rules_source_active", "source_id", "is_active", "rule_status"))
    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("source_tables.id", ondelete="CASCADE"))
    field_name: Mapped[str | None] = mapped_column(String(255))
    data_type: Mapped[str | None] = mapped_column(String(100))
    is_required: Mapped[bool] = mapped_column(Boolean, default=False)
    check_type: Mapped[str] = mapped_column(String(50))
    check_params: Mapped[dict] = mapped_column(JSON_TYPE, default=dict)
    severity: Mapped[str] = mapped_column(String(10), default="high")
    rule_status: Mapped[str] = mapped_column(String(20), default="approved")
    comment: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    source: Mapped["SourceTable"] = relationship(back_populates="rules")
    results: Mapped[list["ValidationResult"]] = relationship(back_populates="rule")

class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint("status IN ('running','ok','error','crashed','skipped')", name="ck_run_status"),
        Index("ix_runs_system_started", "system_id", "started_at"),
        Index("ix_runs_status_finished", "status", "finished_at"))
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    system_id: Mapped[int] = mapped_column(ForeignKey("systems.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(20), default="running")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    system: Mapped["System"] = relationship(back_populates="runs")
    steps: Mapped[list["RunStep"]] = relationship(back_populates="run", cascade="all, delete-orphan")
    validation_results: Mapped[list["ValidationResult"]] = relationship(back_populates="run", cascade="all, delete-orphan")
    events: Mapped[list["EventLog"]] = relationship(back_populates="run", cascade="all, delete-orphan")

class RunStep(Base):
    __tablename__ = "run_steps"
    __table_args__ = (
        UniqueConstraint("run_id", "step_id", name="uq_run_step"),
        CheckConstraint("status IN ('running','ok','error','crashed','skipped')", name="ck_run_step_status"),
        Index("ix_run_steps_run", "run_id"))
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.run_id", ondelete="CASCADE"))
    step_id: Mapped[int] = mapped_column(ForeignKey("steps_dict.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(20), default="running")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(BigInteger)
    error_text: Mapped[str | None] = mapped_column(Text)
    run: Mapped["Run"] = relationship(back_populates="steps")
    step: Mapped["StepDict"] = relationship(back_populates="run_steps")
    validation_results: Mapped[list["ValidationResult"]] = relationship(back_populates="run_step")

class ValidationResult(Base):
    __tablename__ = "validation_results"
    __table_args__ = (
        CheckConstraint("status IN ('ok','error','missing')", name="ck_result_status"),
        Index("ix_results_run", "run_id"), Index("ix_results_rule", "rule_id"))
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.run_id", ondelete="CASCADE"))
    run_step_id: Mapped[int | None] = mapped_column(ForeignKey("run_steps.id", ondelete="SET NULL"))
    rule_id: Mapped[int | None] = mapped_column(ForeignKey("validation_rules.id", ondelete="SET NULL"))
    expected: Mapped[object | None] = mapped_column(JSON_TYPE)
    actual: Mapped[object | None] = mapped_column(JSON_TYPE)
    status: Mapped[str] = mapped_column(String(20))
    message: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    run: Mapped["Run"] = relationship(back_populates="validation_results")
    run_step: Mapped["RunStep | None"] = relationship(back_populates="validation_results")
    rule: Mapped["ValidationRule | None"] = relationship(back_populates="results")

class EventLog(Base):
    __tablename__ = "event_log"
    __table_args__ = (UniqueConstraint("run_id", "event_hash", name="uq_event_run_hash"),
                      Index("ix_event_run_created", "run_id", "created_at"))
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.run_id", ondelete="CASCADE"))
    service_name: Mapped[str] = mapped_column(String(150))
    event_type: Mapped[str] = mapped_column(String(150))
    event_hash: Mapped[str] = mapped_column(String(128))
    previous_hash: Mapped[str | None] = mapped_column(String(128))
    payload: Mapped[dict] = mapped_column(JSON_TYPE, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    run: Mapped["Run"] = relationship(back_populates="events")
