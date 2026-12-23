"""Persistent analysis, evidence, and version records."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, JSON, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


class AnalysisRecord(Base):
    __tablename__ = "analyses"
    __table_args__ = (Index("ix_analyses_created_at", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    logical_symbol: Mapped[str] = mapped_column(String(16), nullable=False)
    broker_symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    request_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    decision: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    reason_code: Mapped[str | None] = mapped_column(String(96), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    macro_execution_id: Mapped[int | None] = mapped_column(ForeignKey("macro_executions.id"), nullable=True)
    evidence: Mapped[list["AnalysisEvidence"]] = relationship(back_populates="analysis", cascade="all, delete-orphan")
    versions: Mapped[list["AnalysisVersion"]] = relationship(back_populates="analysis", cascade="all, delete-orphan")


class AnalysisEvidence(Base):
    __tablename__ = "analysis_evidence"
    __table_args__ = (Index("ix_analysis_evidence_analysis_id", "analysis_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    analysis_id: Mapped[int] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), nullable=False)
    evidence_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    source: Mapped[str | None] = mapped_column(String(256), nullable=True)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    data: Mapped[dict | list | None] = mapped_column(JSON, nullable=True)
    analysis: Mapped[AnalysisRecord] = relationship(back_populates="evidence")


class AnalysisVersion(Base):
    __tablename__ = "analysis_versions"
    __table_args__ = (
        UniqueConstraint("analysis_id", "component", name="uq_analysis_versions_component"),
        Index("ix_analysis_versions_analysis_id", "analysis_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    analysis_id: Mapped[int] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), nullable=False)
    component: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[str] = mapped_column(String(128), nullable=False)
    model_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    configuration: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    analysis: Mapped[AnalysisRecord] = relationship(back_populates="versions")


class ProviderCredential(Base):
    __tablename__ = "provider_credentials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    encrypted_secret: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class MacroExecution(Base):
    """Immutable result of one instrument-specific macro refresh."""

    __tablename__ = "macro_executions"
    __table_args__ = (Index("ix_macro_executions_lookup", "logical_symbol", "state", "completed_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    logical_symbol: Mapped[str] = mapped_column(String(16), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Legacy columns kept nullable for existing databases without migration;
    # new records store only `report` and never populate items/rss_evidence.
    items: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # Structured macroeconomic report (schema v9).
    report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Evidence of the web research that produced the report.
    research: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    rss_evidence: Mapped[list | None] = mapped_column(JSON, nullable=True)
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    model_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(96), nullable=True)
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)


class HttpRequestLog(Base):
    """Raw HTTP request/response exchange recorded locally for debugging."""

    __tablename__ = "http_request_logs"
    __table_args__ = (
        Index("ix_http_request_logs_received_at", "received_at"),
        Index("ix_http_request_logs_endpoint", "endpoint"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(255), nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False)
    request_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_headers: Mapped[dict] = mapped_column(JSON, nullable=False)
    request_body: Mapped[str] = mapped_column(Text, nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_headers: Mapped[dict] = mapped_column(JSON, nullable=False)
    response_body: Mapped[str] = mapped_column(Text, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
