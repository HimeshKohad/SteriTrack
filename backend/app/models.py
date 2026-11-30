from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def new_id() -> str:
    return str(uuid4())


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(300))
    role: Mapped[str] = mapped_column(String(40), index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class UserSession(Base):
    __tablename__ = "user_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    csrf_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Material(Base):
    __tablename__ = "materials"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    description: Mapped[str] = mapped_column(String(200))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class MaterialTransformationMap(Base):
    __tablename__ = "material_transformation_maps"
    __table_args__ = (UniqueConstraint("from_material_id", "to_material_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    from_material_id: Mapped[str] = mapped_column(ForeignKey("materials.id"))
    to_material_id: Mapped[str] = mapped_column(ForeignKey("materials.id"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Batch(Base):
    """Stable lot identity. Its identity does not change when an LP material transforms."""

    __tablename__ = "batches"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    lot_code: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    expiry_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class Location(Base):
    __tablename__ = "locations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    sequence: Mapped[int] = mapped_column(default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class ProductionOrder(Base):
    __tablename__ = "production_orders"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    order_number: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(30), default="COMPLETED")
    planned_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    actual_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class ProcessOrder(Base):
    __tablename__ = "process_orders"
    __table_args__ = (
        CheckConstraint("status IN ('ASSIGNED','IN_PROGRESS','COMPLETED','RELEASED')"),
        UniqueConstraint("order_number"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    order_number: Mapped[str] = mapped_column(String(50), index=True)
    status: Mapped[str] = mapped_column(String(30), default="ASSIGNED", index=True)
    room_code: Mapped[str] = mapped_column(String(30), default="ROOM_1")
    review_status: Mapped[str] = mapped_column(String(40), default="NOT_READY", index=True)
    cycle_status: Mapped[str] = mapped_column(String(30), default="NOT_STARTED")
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    started_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    version: Mapped[int] = mapped_column(default=1)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProcessOrderProductionOrder(Base):
    __tablename__ = "process_order_production_orders"
    __table_args__ = (UniqueConstraint("process_order_id", "production_order_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    process_order_id: Mapped[str] = mapped_column(ForeignKey("process_orders.id", ondelete="RESTRICT"))
    production_order_id: Mapped[str] = mapped_column(ForeignKey("production_orders.id", ondelete="RESTRICT"))


class MasterLicensePlate(Base):
    __tablename__ = "master_license_plates"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    mlp_number: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    location_code: Mapped[str] = mapped_column(ForeignKey("locations.code"), index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    version: Mapped[int] = mapped_column(default=1, server_default="1")


class LicensePlate(Base):
    __tablename__ = "license_plates"
    __table_args__ = (
        CheckConstraint("quantity >= 0"),
        Index("ix_lp_location_status", "location_code", "status"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    lp_number: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    material_id: Mapped[str] = mapped_column(ForeignKey("materials.id"))
    batch_id: Mapped[str] = mapped_column(ForeignKey("batches.id"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    unit: Mapped[str] = mapped_column(String(20), default="EA")
    location_code: Mapped[str] = mapped_column(ForeignKey("locations.code"), index=True)
    status: Mapped[str] = mapped_column(String(30), default="AVAILABLE", index=True)
    version: Mapped[int] = mapped_column(default=1)
    parent_mlp_id: Mapped[str | None] = mapped_column(ForeignKey("master_license_plates.id"), nullable=True, index=True)


class ProcessOrderLP(Base):
    __tablename__ = "process_order_lps"
    __table_args__ = (UniqueConstraint("process_order_id", "lp_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    process_order_id: Mapped[str] = mapped_column(ForeignKey("process_orders.id", ondelete="RESTRICT"), index=True)
    lp_id: Mapped[str] = mapped_column(ForeignKey("license_plates.id", ondelete="RESTRICT"), index=True)
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Movement(Base):
    __tablename__ = "movements"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    process_order_id: Mapped[str] = mapped_column(ForeignKey("process_orders.id"), index=True)
    from_location: Mapped[str] = mapped_column(String(30))
    to_location: Mapped[str] = mapped_column(String(30))
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(String(200), default="Next location")
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MovementLine(Base):
    __tablename__ = "movement_lines"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    movement_id: Mapped[str] = mapped_column(ForeignKey("movements.id", ondelete="RESTRICT"), index=True)
    lp_id: Mapped[str] = mapped_column(ForeignKey("license_plates.id"))


class InventoryTransaction(Base):
    __tablename__ = "inventory_transactions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    transaction_type: Mapped[str] = mapped_column(String(40))
    process_order_id: Mapped[str | None] = mapped_column(ForeignKey("process_orders.id"), nullable=True, index=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(String(200))
    details: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class InventoryTransactionLine(Base):
    __tablename__ = "inventory_transaction_lines"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    transaction_id: Mapped[str] = mapped_column(ForeignKey("inventory_transactions.id", ondelete="RESTRICT"), index=True)
    lp_id: Mapped[str] = mapped_column(ForeignKey("license_plates.id"))
    before_status: Mapped[str] = mapped_column(String(30))
    after_status: Mapped[str] = mapped_column(String(30))
    before_location: Mapped[str] = mapped_column(String(30))
    after_location: Mapped[str] = mapped_column(String(30))
    before_material_id: Mapped[str] = mapped_column(ForeignKey("materials.id"))
    after_material_id: Mapped[str] = mapped_column(ForeignKey("materials.id"))
    before_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    after_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))


class SterilizationLoad(Base):
    __tablename__ = "sterilization_loads"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    process_order_id: Mapped[str] = mapped_column(ForeignKey("process_orders.id"), unique=True)
    resource_code: Mapped[str] = mapped_column(String(60), default="STERILIZER-01")


class CycleAttempt(Base):
    __tablename__ = "cycle_attempts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    load_id: Mapped[str] = mapped_column(ForeignKey("sterilization_loads.id"), index=True)
    attempt_number: Mapped[int]
    outcome: Mapped[str] = mapped_column(String(20))
    parameters: Mapped[str] = mapped_column(Text, default="{}")
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("load_id", "attempt_number"),)


class CycleDisposition(Base):
    __tablename__ = "cycle_dispositions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    cycle_attempt_id: Mapped[str] = mapped_column(ForeignKey("cycle_attempts.id"), unique=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    comments: Mapped[str] = mapped_column(Text)
    retry_authorized: Mapped[bool] = mapped_column(Boolean, default=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MaterialTransformation(Base):
    __tablename__ = "material_transformations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    cycle_attempt_id: Mapped[str] = mapped_column(ForeignKey("cycle_attempts.id"), index=True)
    lp_id: Mapped[str] = mapped_column(ForeignKey("license_plates.id"))
    batch_id: Mapped[str] = mapped_column(ForeignKey("batches.id"))
    from_material_id: Mapped[str] = mapped_column(ForeignKey("materials.id"))
    to_material_id: Mapped[str] = mapped_column(ForeignKey("materials.id"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FormVersion(Base):
    __tablename__ = "form_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(100))
    version: Mapped[int] = mapped_column(default=1)
    definition_json: Mapped[str] = mapped_column(Text)
    published: Mapped[bool] = mapped_column(Boolean, default=True)


class FormExecution(Base):
    __tablename__ = "form_executions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    process_order_id: Mapped[str] = mapped_column(ForeignKey("process_orders.id"), index=True)
    form_version_id: Mapped[str] = mapped_column(ForeignKey("form_versions.id"))
    revision: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(30), default="DRAFT")
    submitted_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class FormResponse(Base):
    __tablename__ = "form_responses"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    execution_id: Mapped[str] = mapped_column(ForeignKey("form_executions.id", ondelete="RESTRICT"), index=True)
    field_key: Mapped[str] = mapped_column(String(80))
    value: Mapped[str] = mapped_column(Text)


class ReviewRevision(Base):
    __tablename__ = "review_revisions"
    __table_args__ = (UniqueConstraint("process_order_id", "revision"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    process_order_id: Mapped[str] = mapped_column(ForeignKey("process_orders.id"), index=True)
    revision: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(30), default="PENDING_QA")
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("review_revisions.id", ondelete="RESTRICT"), index=True)
    stage: Mapped[str] = mapped_column(String(30))
    decision: Mapped[str] = mapped_column(String(20))
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    comments: Mapped[str] = mapped_column(Text, default="")
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    entity_type: Mapped[str] = mapped_column(String(60))
    entity_id: Mapped[str] = mapped_column(String(36), index=True)
    action: Mapped[str] = mapped_column(String(80))
    details: Mapped[str] = mapped_column(Text, default="{}")
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EDHRDocument(Base):
    __tablename__ = 'edhr_documents'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    process_order_id: Mapped[str] = mapped_column(ForeignKey('process_orders.id'), unique=True)
    report_number: Mapped[str] = mapped_column(String(90), unique=True)
    content_json: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[str] = mapped_column(ForeignKey('users.id'))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

