"""SQLModel database tables and Pydantic API schemas."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field as PydanticField
from sqlalchemy import Column, JSON, Text
from sqlmodel import Field, Relationship, SQLModel


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class SubmissionStatus(str, Enum):
    PROCESSING = "processing"
    APPROVED = "approved"
    PENDING = "pending"
    REJECTED = "rejected"


class DocumentSlot(str, Enum):
    TAX_CERTIFICATE = "tax_certificate"
    BANK_LETTER = "bank_letter"
    INCORPORATION_CERT = "incorporation_cert"
    COMPLIANCE_DOC = "compliance_doc"
    OTHER = "other"


class CheckSeverity(str, Enum):
    PASS = "pass"
    INFO = "info"
    WARNING = "warning"
    ACTION_REQUIRED = "action_required"
    CRITICAL_REJECT = "critical_reject"


class VendorSubmission(SQLModel, table=True):
    """Primary vendor onboarding submission record."""

    __tablename__ = "vendor_submissions"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True)
    reference_code: str = Field(index=True, unique=True)
    created_at: datetime = Field(default_factory=utc_now, index=True)
    updated_at: datetime = Field(default_factory=utc_now)
    processed_at: datetime | None = None

    # Decision outputs
    status: str = Field(default=SubmissionStatus.PROCESSING.value, index=True)
    risk_score: int = Field(default=0)
    risk_tier: str = Field(default="medium")
    decision_summary: str = Field(default="", sa_column=Column(Text, nullable=False, default=""))
    edge_cases_triggered: list[str] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    communication_subject: str = Field(default="")
    communication_body: str = Field(default="", sa_column=Column(Text, nullable=False, default=""))
    llm_insights: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )

    # Human-in-the-loop review override
    reviewer_name: str | None = None
    reviewer_decision: str | None = None
    reviewer_notes: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    reviewed_at: datetime | None = None

    # Submitted company details
    legal_name: str = Field(index=True)
    trade_name: str = Field(default="")
    country: str = Field(index=True)
    entity_type: str = Field(default="")
    registration_number: str = Field(default="")
    incorporation_date: str = Field(default="")
    registered_address: str = Field(default="")
    website: str = Field(default="")
    contact_name: str = Field(default="")
    contact_email: str = Field(default="")
    contact_phone: str = Field(default="")

    # Submitted tax registration
    tax_id: str = Field(default="", index=True)
    tax_id_type: str = Field(default="")
    tax_classification: str = Field(default="")

    # Submitted banking info
    bank_account_holder: str = Field(default="")
    bank_name: str = Field(default="")
    account_number: str = Field(default="")
    routing_or_swift_or_ifsc: str = Field(default="")
    iban: str = Field(default="")
    currency: str = Field(default="USD")

    # Risk & spend tiering
    vendor_category: str = Field(default="Software/SaaS")
    expected_annual_spend_usd: float = Field(default=10000.0)
    is_related_party_or_pep: bool = Field(default=False)

    # Demo / metadata
    scenario_tag: str | None = Field(default=None, index=True)

    documents: List["VendorDocument"] = Relationship(
        back_populates="submission",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )
    checks: List["ValidationCheck"] = Relationship(
        back_populates="submission",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )
    audit_events: List["AuditEvent"] = Relationship(
        back_populates="submission",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )


class VendorDocument(SQLModel, table=True):
    """Uploaded PDF artifact + PyMuPDF/OCR/LLM extraction output."""

    __tablename__ = "vendor_documents"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True)
    submission_id: str = Field(foreign_key="vendor_submissions.id", index=True)
    slot_type: str = Field(default=DocumentSlot.OTHER.value)
    detected_doc_type: str = Field(default="unknown")
    filename: str
    file_path: str
    file_size_bytes: int = 0
    sha256_hash: str = Field(default="", index=True)
    page_count: int = 0
    extraction_method: str = Field(default="pending")
    ocr_confidence: float = Field(default=1.0)
    raw_text: str = Field(default="", sa_column=Column(Text, nullable=False, default=""))
    extracted_fields: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    created_at: datetime = Field(default_factory=utc_now)

    submission: Optional["VendorSubmission"] = Relationship(back_populates="documents")


class ValidationCheck(SQLModel, table=True):
    """Individual deterministic/AI validation check explaining the decision."""

    __tablename__ = "validation_checks"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True)
    submission_id: str = Field(foreign_key="vendor_submissions.id", index=True)
    rule_id: str = Field(index=True)
    category: str
    severity: str = Field(index=True)
    field: str = Field(default="")
    expected: str = Field(default="")
    actual: str = Field(default="")
    message: str = Field(default="", sa_column=Column(Text, nullable=False, default=""))
    evidence: str = Field(default="", sa_column=Column(Text, nullable=False, default=""))
    edge_case_code: str | None = Field(default=None, index=True)
    created_at: datetime = Field(default_factory=utc_now)

    submission: Optional["VendorSubmission"] = Relationship(back_populates="checks")


class AuditEvent(SQLModel, table=True):
    """Immutable audit trail for compliance and procurement traceability."""

    __tablename__ = "audit_events"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True)
    submission_id: str = Field(foreign_key="vendor_submissions.id", index=True)
    timestamp: datetime = Field(default_factory=utc_now, index=True)
    actor: str = Field(default="system")
    event_type: str
    details: str = Field(default="", sa_column=Column(Text, nullable=False, default=""))
    metadata_json: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )

    submission: Optional["VendorSubmission"] = Relationship(back_populates="audit_events")


# --- API Request / Response DTOs ---


class ReviewerDecisionRequest(BaseModel):
    reviewer_name: str = PydanticField(min_length=2, max_length=120)
    decision: SubmissionStatus
    notes: str = PydanticField(min_length=3, max_length=2000)


class DocumentRead(BaseModel):
    id: str
    slot_type: str
    detected_doc_type: str
    filename: str
    file_size_bytes: int
    sha256_hash: str
    page_count: int
    extraction_method: str
    ocr_confidence: float
    raw_text: str
    extracted_fields: dict[str, Any]
    created_at: datetime


class ValidationCheckRead(BaseModel):
    id: str
    rule_id: str
    category: str
    severity: str
    field: str
    expected: str
    actual: str
    message: str
    evidence: str
    edge_case_code: str | None


class AuditEventRead(BaseModel):
    id: str
    timestamp: datetime
    actor: str
    event_type: str
    details: str
    metadata_json: dict[str, Any]


class SubmissionSummaryRead(BaseModel):
    id: str
    reference_code: str
    created_at: datetime
    processed_at: datetime | None
    status: str
    risk_score: int
    risk_tier: str
    decision_summary: str
    edge_cases_triggered: list[str]
    legal_name: str
    trade_name: str
    country: str
    tax_id: str
    tax_id_type: str
    bank_account_holder: str
    bank_name: str
    vendor_category: str
    expected_annual_spend_usd: float
    scenario_tag: str | None
    document_count: int = 0
    check_counts: dict[str, int] = PydanticField(default_factory=dict)


class SubmissionDetailRead(BaseModel):
    id: str
    reference_code: str
    created_at: datetime
    updated_at: datetime
    processed_at: datetime | None
    status: str
    risk_score: int
    risk_tier: str
    decision_summary: str
    edge_cases_triggered: list[str]
    communication_subject: str
    communication_body: str
    llm_insights: dict[str, Any]
    reviewer_name: str | None
    reviewer_decision: str | None
    reviewer_notes: str | None
    reviewed_at: datetime | None
    legal_name: str
    trade_name: str
    country: str
    entity_type: str
    registration_number: str
    incorporation_date: str
    registered_address: str
    website: str
    contact_name: str
    contact_email: str
    contact_phone: str
    tax_id: str
    tax_id_type: str
    tax_classification: str
    bank_account_holder: str
    bank_name: str
    account_number: str
    routing_or_swift_or_ifsc: str
    iban: str
    currency: str
    vendor_category: str
    expected_annual_spend_usd: float
    is_related_party_or_pep: bool
    scenario_tag: str | None
    documents: list[DocumentRead]
    checks: list[ValidationCheckRead]
    audit_events: list[AuditEventRead]
