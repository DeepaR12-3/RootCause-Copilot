"""SQLAlchemy models for the platform database.

Design notes:
- incident_evidence rows are immutable (a database trigger blocks UPDATE and DELETE).
  Analysis reads a frozen snapshot, so results can be reproduced and audited.
- One incident can have many diagnosis_results, one per mode/model/prompt version.
- hypothesis_citations is what lets the validator prove every claim has a real source.
"""
import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id() -> uuid.UUID:
    return uuid.uuid4()


class Base(DeclarativeBase):
    pass


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)


def _ts() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('viewer','engineer','admin')", name="ck_user_role"),)

    id: Mapped[uuid.UUID] = _pk()
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="viewer")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = _ts()


class Cluster(Base):
    __tablename__ = "clusters"

    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    runtime: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = _ts()
    namespaces: Mapped[list["Namespace"]] = relationship(back_populates="cluster")


class Namespace(Base):
    __tablename__ = "namespaces"
    __table_args__ = (UniqueConstraint("cluster_id", "name", name="uq_namespace"),)

    id: Mapped[uuid.UUID] = _pk()
    cluster_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clusters.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = _ts()
    cluster: Mapped[Cluster] = relationship(back_populates="namespaces")
    services: Mapped[list["Service"]] = relationship(back_populates="namespace")


class Service(Base):
    __tablename__ = "services"
    __table_args__ = (UniqueConstraint("namespace_id", "name", name="uq_service"),)

    id: Mapped[uuid.UUID] = _pk()
    namespace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("namespaces.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = _ts()
    namespace: Mapped[Namespace] = relationship(back_populates="services")


class FaultInjectionRun(Base):
    """One injected fault. The expected cause is kept here and never given to analysis."""

    __tablename__ = "fault_injection_runs"
    __table_args__ = (Index("ix_fault_runs_batch", "batch_id"),)

    id: Mapped[uuid.UUID] = _pk()
    batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    scenario: Mapped[str] = mapped_column(String(64), nullable=False)
    runtime: Mapped[str] = mapped_column(String(16), nullable=False)
    target_service: Mapped[str | None] = mapped_column(String(64))
    expected_cause: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="running", nullable=False)
    injected_at: Mapped[datetime] = _ts()
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    detected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    incident_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("incidents.id"))
    notes: Mapped[str | None] = mapped_column(Text)


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint("status IN ('open','resolved')", name="ck_incident_status"),
        CheckConstraint("severity IN ('info','warning','critical')", name="ck_incident_severity"),
        Index("ix_incidents_status_detected", "status", "detected_at"),
        Index("ix_incidents_service", "service_name"),
    )

    id: Mapped[uuid.UUID] = _pk()
    service_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("services.id"))
    service_name: Mapped[str] = mapped_column(String(64), nullable=False)
    affected_services: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    type: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="open", nullable=False)
    signals: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    detected_at: Mapped[datetime] = _ts()
    last_seen_at: Mapped[datetime] = _ts()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    evidence_collected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    validated_for_kb: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    evidence: Mapped[list["IncidentEvidence"]] = relationship(back_populates="incident")
    diagnoses: Mapped[list["DiagnosisResult"]] = relationship(back_populates="incident")


class IncidentEvidence(Base):
    __tablename__ = "incident_evidence"
    __table_args__ = (
        Index("ix_evidence_incident_source", "incident_id", "source"),
        Index("ix_evidence_service_time", "service_name", "observed_at"),
    )

    id: Mapped[uuid.UUID] = _pk()
    incident_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("incidents.id"), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    evidence_type: Mapped[str] = mapped_column(String(64), nullable=False)
    service_name: Mapped[str] = mapped_column(String(64), nullable=False)
    observed_at: Mapped[datetime] = _ts()
    severity: Mapped[str] = mapped_column(String(16), default="info", nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, default="", nullable=False)
    extra: Mapped[dict] = mapped_column("metadata", JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = _ts()
    incident: Mapped[Incident] = relationship(back_populates="evidence")


class DiagnosisResult(Base):
    """One analysis run over an incident's frozen evidence."""

    __tablename__ = "diagnosis_results"
    __table_args__ = (
        CheckConstraint("mode IN ('rules','llm','combined')", name="ck_diagnosis_mode"),
        CheckConstraint("status IN ('queued','running','done','failed')", name="ck_diagnosis_status"),
        Index("ix_diagnosis_queue", "status", "created_at"),
        Index("ix_diagnosis_incident", "incident_id"),
    )

    id: Mapped[uuid.UUID] = _pk()
    incident_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("incidents.id"), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="queued", nullable=False)
    model_name: Mapped[str | None] = mapped_column(String(64))
    prompt_version: Mapped[str | None] = mapped_column(String(16))
    undetermined: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    facts: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    inferences: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    llm_status: Mapped[str | None] = mapped_column(String(32))
    validator_report: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _ts()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    incident: Mapped[Incident] = relationship(back_populates="diagnoses")
    hypotheses: Mapped[list["RootCauseHypothesis"]] = relationship(
        back_populates="diagnosis", order_by="RootCauseHypothesis.rank"
    )


class RootCauseHypothesis(Base):
    __tablename__ = "root_cause_hypotheses"
    __table_args__ = (
        CheckConstraint("support_level IN ('strong','moderate','weak')", name="ck_support_level"),
        Index("ix_hypothesis_diagnosis", "diagnosis_id", "rank"),
    )

    id: Mapped[uuid.UUID] = _pk()
    diagnosis_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("diagnosis_results.id"), nullable=False)
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    cause_category: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    support_level: Mapped[str] = mapped_column(String(16), nullable=False)
    origin: Mapped[str] = mapped_column(String(16), nullable=False)
    diagnosis: Mapped[DiagnosisResult] = relationship(back_populates="hypotheses")
    citations: Mapped[list["HypothesisCitation"]] = relationship(back_populates="hypothesis")
    actions: Mapped[list["RemediationAction"]] = relationship(back_populates="hypothesis")


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        CheckConstraint("status IN ('active','quarantined')", name="ck_document_status"),
        Index("ix_documents_status", "status"),
    )

    id: Mapped[uuid.UUID] = _pk()
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    source: Mapped[str] = mapped_column(String(255), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    license: Mapped[str] = mapped_column(String(64), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    quarantine_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()
    chunks: Mapped[list["KnowledgeChunk"]] = relationship(back_populates="document")


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (Index("ix_chunks_document", "document_id"),)

    # A plain integer because FAISS addresses vectors by 64-bit integer id.
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("knowledge_documents.id"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    heading: Mapped[str | None] = mapped_column(String(255))
    text: Mapped[str] = mapped_column(Text, nullable=False)
    document: Mapped[KnowledgeDocument] = relationship(back_populates="chunks")


class HypothesisCitation(Base):
    __tablename__ = "hypothesis_citations"
    __table_args__ = (
        CheckConstraint(
            "(evidence_id IS NOT NULL) <> (chunk_id IS NOT NULL)", name="ck_citation_one_target"
        ),
        Index("ix_citations_hypothesis", "hypothesis_id"),
    )

    id: Mapped[uuid.UUID] = _pk()
    hypothesis_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("root_cause_hypotheses.id"), nullable=False)
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("incident_evidence.id"))
    chunk_id: Mapped[int | None] = mapped_column(ForeignKey("knowledge_chunks.id"))
    relation: Mapped[str] = mapped_column(String(16), default="supports", nullable=False)
    hypothesis: Mapped[RootCauseHypothesis] = relationship(back_populates="citations")
    evidence: Mapped[IncidentEvidence | None] = relationship()
    chunk: Mapped[KnowledgeChunk | None] = relationship()


class RemediationAction(Base):
    __tablename__ = "remediation_actions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('proposed','approved','rejected','executed','verified','failed')",
            name="ck_action_status",
        ),
        Index("ix_actions_status", "status"),
    )

    id: Mapped[uuid.UUID] = _pk()
    hypothesis_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("root_cause_hypotheses.id"))
    incident_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("incidents.id"), nullable=False)
    action_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target: Mapped[str] = mapped_column(String(64), nullable=False)
    parameters: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    risk: Mapped[str] = mapped_column(String(16), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="proposed", nullable=False)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _ts()
    hypothesis: Mapped[RootCauseHypothesis | None] = relationship(back_populates="actions")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_time", "created_at"),)

    id: Mapped[uuid.UUID] = _pk()
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target: Mapped[str | None] = mapped_column(String(255))
    details: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = _ts()


class EvaluationRun(Base):
    """Score for one (fault run, diagnosis mode) pair. Metrics are computed from these rows."""

    __tablename__ = "evaluation_runs"
    __table_args__ = (
        UniqueConstraint("fault_run_id", "mode", "model_name", name="uq_evaluation"),
        Index("ix_evaluation_batch", "batch_id"),
    )

    id: Mapped[uuid.UUID] = _pk()
    batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    fault_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("fault_injection_runs.id"), nullable=False)
    diagnosis_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("diagnosis_results.id"))
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    model_name: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    expected_cause: Mapped[str | None] = mapped_column(String(64))
    predicted_causes: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    top1_correct: Mapped[bool | None] = mapped_column(Boolean)
    top3_correct: Mapped[bool | None] = mapped_column(Boolean)
    evidence_relevance: Mapped[float | None] = mapped_column(Float)
    detection_delay_s: Mapped[float | None] = mapped_column(Float)
    diagnosis_time_s: Mapped[float | None] = mapped_column(Float)
    false_positive: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = _ts()


class AppSetting(Base):
    """Runtime-editable settings, e.g. detection thresholds."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = _ts()
