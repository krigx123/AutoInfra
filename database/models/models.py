
import uuid
from datetime import datetime

from sqlalchemy import (
    String, Text, Float, Boolean, Integer,
    ForeignKey, UniqueConstraint, CheckConstraint,
    DateTime, func
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Factory(Base):
    __tablename__ = "factories"

    factory_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    factory_name: Mapped[str] = mapped_column(String(150), nullable=False)
    location: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Machine(Base):
    __tablename__ = "machines"

    machine_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    factory_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("factories.factory_id"), nullable=False)
    machine_name: Mapped[str] = mapped_column(String(150), nullable=False)
    machine_type: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Component(Base):
    __tablename__ = "components"

    component_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    machine_id: Mapped[str] = mapped_column(String(100), ForeignKey("machines.machine_id"), nullable=False)
    component_name: Mapped[str] = mapped_column(String(150), nullable=False)
    component_type: Mapped[str | None] = mapped_column(String(100))


class Sensor(Base):
    __tablename__ = "sensors"

    sensor_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    sensor_name: Mapped[str | None] = mapped_column(String(150))
    sensor_type: Mapped[str | None] = mapped_column(String(100))
    unit: Mapped[str | None] = mapped_column(String(30))


class SensorMapping(Base):
    __tablename__ = "sensor_mappings"
    __table_args__ = (UniqueConstraint("sensor_id", "component_id"),)

    mapping_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    sensor_id: Mapped[str] = mapped_column(String(100), ForeignKey("sensors.sensor_id"), nullable=False)
    component_id: Mapped[str] = mapped_column(String(100), ForeignKey("components.component_id"), nullable=False)


class AnomalyEvent(Base):
    __tablename__ = "anomaly_events"
    __table_args__ = (
        CheckConstraint(
            "anomaly_status IN ('NORMAL', 'POTENTIAL_ANOMALY')",
            name="valid_anomaly_status"
        ),
        UniqueConstraint(
            "machine_id", "component_id", "event_timestamp", "model_version",
            name="unique_anomaly_event"
        ),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    machine_id: Mapped[str] = mapped_column(String(100), ForeignKey("machines.machine_id"), nullable=False)
    component_id: Mapped[str] = mapped_column(String(100), ForeignKey("components.component_id"), nullable=False)
    sensor_id: Mapped[str] = mapped_column(String(100), ForeignKey("sensors.sensor_id"), nullable=False)
    event_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reconstruction_error: Mapped[float] = mapped_column(Float, nullable=False)
    anomaly_threshold: Mapped[float] = mapped_column(Float, nullable=False)
    anomaly_status: Mapped[str] = mapped_column(String(30), nullable=False)
    clipping_flag: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    model_version: Mapped[str] = mapped_column(String(100), nullable=False)
    feature_errors: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MaintenanceRecord(Base):
    __tablename__ = "maintenance_records"

    maintenance_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    machine_id: Mapped[str] = mapped_column(String(100), ForeignKey("machines.machine_id"), nullable=False)
    component_id: Mapped[str | None] = mapped_column(String(100), ForeignKey("components.component_id"))
    maintenance_type: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    performed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # migration f4a9c2d71e08: the signed-in user who recorded it (NULL for records made before authentication)
    performed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))


class TechnicalDocument(Base):
    __tablename__ = "technical_documents"

    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    document_title: Mapped[str] = mapped_column(String(255), nullable=False)
    document_code: Mapped[str | None] = mapped_column(String(100), unique=True)
    file_path: Mapped[str | None] = mapped_column(Text)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Source and provenance (migration e2b8d4a61c35); filled from data/manuals/source_registry.json
    source_type: Mapped[str | None] = mapped_column(String(40))
    source_name: Mapped[str | None] = mapped_column(String(255))
    document_type: Mapped[str | None] = mapped_column(String(80))
    document_url: Mapped[str | None] = mapped_column(Text)
    publication_date: Mapped[str | None] = mapped_column(String(32))
    verification_status: Mapped[str | None] = mapped_column(Text)
    equipment_type: Mapped[str | None] = mapped_column(String(120))
    bearing_type: Mapped[str | None] = mapped_column(String(160))
    provenance: Mapped[dict | None] = mapped_column(JSONB)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    chunk_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("technical_documents.document_id", ondelete="CASCADE"), nullable=False)
    section_title: Mapped[str | None] = mapped_column(String(255))
    page_number: Mapped[int | None] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # migration e2b8d4a61c35: last page of the chunk, and its retrieval metadata (topic, faults, status)
    page_end: Mapped[int | None] = mapped_column(Integer)
    chunk_metadata: Mapped[dict | None] = mapped_column(JSONB)


class IngestBatch(Base):
    """One upload or replay step: where new readings came from (added in migration a1c4e2f9d8b1)."""
    __tablename__ = "ingest_batches"

    batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    filename: Mapped[str | None] = mapped_column(String(255))
    rows_received: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_inserted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_flagged: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    warnings: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Notification(Base):
    """A prioritised alert for a bearing (added in migration a1c4e2f9d8b1)."""
    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint("dedupe_key", name="uq_notification_dedupe"),
        CheckConstraint("priority IN ('P1','P2','P3','P4')", name="ck_notification_priority"),
        CheckConstraint("status IN ('OPEN','ACKNOWLEDGED','SNOOZED','RESOLVED','SUPERSEDED')", name="ck_notification_status"),
    )

    notification_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    machine_id: Mapped[str] = mapped_column(String(100), ForeignKey("machines.machine_id"), nullable=False)
    component_id: Mapped[str] = mapped_column(String(100), ForeignKey("components.component_id"), nullable=False)
    priority: Mapped[str] = mapped_column(String(2), nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    reasons: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    respond_within_hours: Mapped[float | None] = mapped_column(Float)
    first_event_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_event_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    occurrences: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    risk_score: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="OPEN")
    acknowledged_by: Mapped[str | None] = mapped_column(String(100))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)
    backfilled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    delivered: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class IncidentReport(Base):
    """A generated incident report, stored as generated (added in migration c7e3b5a90f12)."""
    __tablename__ = "incident_reports"

    report_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    machine_id: Mapped[str] = mapped_column(String(100), ForeignKey("machines.machine_id"), nullable=False)
    component_id: Mapped[str] = mapped_column(String(100), ForeignKey("components.component_id"), nullable=False)
    event_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fault_code: Mapped[str | None] = mapped_column(String(60))
    fault_hypothesis: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Float)
    risk_score: Mapped[float | None] = mapped_column(Float)
    risk_level: Mapped[str | None] = mapped_column(String(20))
    iso_zone: Mapped[str | None] = mapped_column(String(30))
    human_review_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    provider: Mapped[str | None] = mapped_column(String(120))
    report: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# --------------------------------------------------------------------------- authentication (migration f4a9c2d71e08)
USER_ROLES = ("ADMIN", "ENGINEER", "TECHNICIAN")


class User(Base):
    """An application account. Passwords are stored only as Argon2id hashes (auth/security.py)."""
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('ADMIN', 'ENGINEER', 'TECHNICIAN')", name="ck_users_role"),
        CheckConstraint("email = lower(email)", name="ck_users_email_lower"),
        UniqueConstraint("email", name="uq_users_email"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Bumped on deactivation, role change and password change: every token issued before is rejected.
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class UserAssetAssignment(Base):
    """Which bearings (components) a technician is assigned to."""
    __tablename__ = "user_asset_assignments"
    __table_args__ = (UniqueConstraint("user_id", "component_id", name="uq_user_asset"),)

    assignment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True)
    component_id: Mapped[str] = mapped_column(String(100), ForeignKey("components.component_id", ondelete="CASCADE"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class RevokedToken(Base):
    """Logged-out tokens (by JWT id) until they would have expired anyway."""
    __tablename__ = "revoked_tokens"

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class AppSetting(Base):
    """Application-level settings an administrator can change (key/value)."""
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
