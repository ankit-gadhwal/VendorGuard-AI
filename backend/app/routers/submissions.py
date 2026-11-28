"""Vendor submission, document upload, review override, and metrics API endpoints."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
)
from fastapi.responses import FileResponse
from sqlmodel import Session, select

from app.config import get_settings
from app.db import get_session
from app.models import (
    AuditEvent,
    AuditEventRead,
    DocumentRead,
    ReviewerDecisionRequest,
    SubmissionDetailRead,
    SubmissionSummaryRead,
    ValidationCheck,
    ValidationCheckRead,
    VendorDocument,
    VendorSubmission,
)
from app.services.pipeline import process_submission_pipeline

router = APIRouter(prefix="/api", tags=["submissions"])


def _next_reference_code(session: Session) -> str:
    existing = session.exec(select(VendorSubmission.reference_code)).all()
    max_num = 1000
    for code in existing:
        m = re.search(r"(\d+)$", code or "")
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"VND-2026-{max_num + 1}"


def _build_detail(session: Session, sub: VendorSubmission) -> SubmissionDetailRead:
    docs = session.exec(
        select(VendorDocument)
        .where(VendorDocument.submission_id == sub.id)
        .order_by(VendorDocument.created_at)
    ).all()
    checks = session.exec(
        select(ValidationCheck)
        .where(ValidationCheck.submission_id == sub.id)
        .order_by(ValidationCheck.created_at)
    ).all()
    events = session.exec(
        select(AuditEvent)
        .where(AuditEvent.submission_id == sub.id)
        .order_by(AuditEvent.timestamp)
    ).all()

    return SubmissionDetailRead(
        **sub.model_dump(exclude={"documents", "checks", "audit_events"}),
        documents=[DocumentRead(**d.model_dump()) for d in docs],
        checks=[ValidationCheckRead(**c.model_dump()) for c in checks],
        audit_events=[AuditEventRead(**e.model_dump()) for e in events],
    )


@router.get("/submissions", response_model=list[SubmissionSummaryRead])
def list_submissions(
    status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    edge_case: str | None = Query(default=None),
    session: Session = Depends(get_session),
):
    """List vendor submissions with optional status, search, and edge-case filters."""
    rows = session.exec(
        select(VendorSubmission).order_by(VendorSubmission.created_at.desc())
    ).all()

    summaries: list[SubmissionSummaryRead] = []
    q = (search or "").strip().lower()

    for sub in rows:
        if status and status != "all" and sub.status != status:
            continue
        if edge_case and edge_case != "all" and edge_case not in (sub.edge_cases_triggered or []):
            continue
        if q:
            hay = f"{sub.reference_code} {sub.legal_name} {sub.trade_name} {sub.tax_id} {sub.country}".lower()
            if q not in hay:
                continue

        docs = session.exec(
            select(VendorDocument.id).where(VendorDocument.submission_id == sub.id)
        ).all()
        checks = session.exec(
            select(ValidationCheck.severity).where(ValidationCheck.submission_id == sub.id)
        ).all()
        counts: dict[str, int] = {
            "pass": 0,
            "info": 0,
            "warning": 0,
            "action_required": 0,
            "critical_reject": 0,
        }
        for sev in checks:
            counts[sev] = counts.get(sev, 0) + 1

        summaries.append(
            SubmissionSummaryRead(
                id=sub.id,
                reference_code=sub.reference_code,
                created_at=sub.created_at,
                processed_at=sub.processed_at,
                status=sub.status,
                risk_score=sub.risk_score,
                risk_tier=sub.risk_tier,
                decision_summary=sub.decision_summary,
                edge_cases_triggered=sub.edge_cases_triggered or [],
                legal_name=sub.legal_name,
                trade_name=sub.trade_name,
                country=sub.country,
                tax_id=sub.tax_id,
                tax_id_type=sub.tax_id_type,
                bank_account_holder=sub.bank_account_holder,
                bank_name=sub.bank_name,
                vendor_category=sub.vendor_category,
                expected_annual_spend_usd=sub.expected_annual_spend_usd,
                scenario_tag=sub.scenario_tag,
                document_count=len(docs),
                check_counts=counts,
            )
        )
    return summaries


@router.get("/submissions/{submission_id}", response_model=SubmissionDetailRead)
def get_submission(submission_id: str, session: Session = Depends(get_session)):
    sub = session.get(VendorSubmission, submission_id)
    if not sub:
        raise HTTPException(status_code=404, detail="Submission not found")
    return _build_detail(session, sub)


@router.post("/submissions", response_model=SubmissionDetailRead, status_code=201)
async def create_submission(
    background_tasks: BackgroundTasks,
    payload_json: str = Form(..., description="JSON string of vendor form fields"),
    files: list[UploadFile] = File(default=[]),
    slot_types_json: str = Form(default="[]", description="JSON array matching uploaded files"),
    sync: bool = Query(default=False, description="Run extraction/validation synchronously"),
    session: Session = Depends(get_session),
):
    """
    Accept a vendor onboarding submission (form JSON + uploaded PDF documents)
    and enqueue asynchronous extraction, validation, and decision processing.
    """
    try:
        form_data = json.loads(payload_json)
        slot_types = json.loads(slot_types_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON payload: {exc}") from exc

    if not isinstance(form_data, dict) or not form_data.get("legal_name"):
        raise HTTPException(status_code=400, detail="'legal_name' is required in payload_json")

    sub_id = str(uuid4())
    ref_code = _next_reference_code(session)
    allowed_fields = {
        "legal_name",
        "trade_name",
        "country",
        "entity_type",
        "registration_number",
        "incorporation_date",
        "registered_address",
        "website",
        "contact_name",
        "contact_email",
        "contact_phone",
        "tax_id",
        "tax_id_type",
        "tax_classification",
        "bank_account_holder",
        "bank_name",
        "account_number",
        "routing_or_swift_or_ifsc",
        "iban",
        "currency",
        "vendor_category",
        "expected_annual_spend_usd",
        "is_related_party_or_pep",
        "scenario_tag",
    }
    clean_form = {k: v for k, v in form_data.items() if k in allowed_fields}
    if "country" in clean_form and clean_form["country"]:
        clean_form["country"] = str(clean_form["country"]).strip().upper()

    submission = VendorSubmission(
        id=sub_id,
        reference_code=ref_code,
        status="processing",
        **clean_form,
    )
    session.add(submission)
    session.add(
        AuditEvent(
            submission_id=sub_id,
            actor="vendor_portal",
            event_type="SUBMISSION_CREATED",
            details=f"Received onboarding submission {ref_code} with {len(files)} document(s).",
        )
    )

    settings = get_settings()
    sub_dir = settings.upload_path / sub_id
    sub_dir.mkdir(parents=True, exist_ok=True)

    for idx, upload in enumerate(files):
        safe_name = Path(upload.filename or f"document_{idx + 1}.pdf").name
        dest = sub_dir / f"{idx + 1}_{safe_name}"
        content = await upload.read()
        dest.write_bytes(content)

        slot = slot_types[idx] if idx < len(slot_types) else "other"
        session.add(
            VendorDocument(
                submission_id=sub_id,
                slot_type=slot,
                filename=safe_name,
                file_path=str(dest),
                file_size_bytes=len(content),
            )
        )

    session.commit()

    if sync:
        await process_submission_pipeline(sub_id, session=session)
    else:
        background_tasks.add_task(process_submission_pipeline, sub_id)

    session.refresh(submission)
    return _build_detail(session, submission)


@router.post("/submissions/{submission_id}/resubmit", response_model=SubmissionDetailRead)
async def resubmit_documents(
    submission_id: str,
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(default=[]),
    slot_types_json: str = Form(default="[]"),
    payload_updates_json: str = Form(default="{}"),
    sync: bool = Query(default=False),
    session: Session = Depends(get_session),
):
    """Allow vendor to upload corrected/missing documents or fix form fields and re-run checks."""
    sub = session.get(VendorSubmission, submission_id)
    if not sub:
        raise HTTPException(status_code=404, detail="Submission not found")

    try:
        updates = json.loads(payload_updates_json)
        slot_types = json.loads(slot_types_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON: {exc}") from exc

    editable = {
        "legal_name",
        "trade_name",
        "country",
        "registered_address",
        "website",
        "contact_email",
        "tax_id",
        "tax_id_type",
        "bank_account_holder",
        "bank_name",
        "account_number",
        "routing_or_swift_or_ifsc",
        "iban",
        "expected_annual_spend_usd",
    }
    for k, v in updates.items():
        if k in editable and v is not None:
            setattr(sub, k, v)

    settings = get_settings()
    sub_dir = settings.upload_path / sub.id
    sub_dir.mkdir(parents=True, exist_ok=True)

    for idx, upload in enumerate(files):
        slot = slot_types[idx] if idx < len(slot_types) else "other"
        # Replace previous document in the same slot if slot != other
        if slot != "other":
            existing_slot_docs = session.exec(
                select(VendorDocument).where(
                    VendorDocument.submission_id == sub.id,
                    VendorDocument.slot_type == slot,
                )
            ).all()
            for old_doc in existing_slot_docs:
                session.delete(old_doc)

        safe_name = Path(upload.filename or f"reupload_{idx + 1}.pdf").name
        dest = sub_dir / f"reupload_{uuid4().hex[:6]}_{safe_name}"
        content = await upload.read()
        dest.write_bytes(content)
        session.add(
            VendorDocument(
                submission_id=sub.id,
                slot_type=slot,
                filename=safe_name,
                file_path=str(dest),
                file_size_bytes=len(content),
            )
        )

    sub.status = "processing"
    sub.updated_at = datetime.now(timezone.utc)
    session.add(sub)
    session.add(
        AuditEvent(
            submission_id=sub.id,
            actor="vendor_portal",
            event_type="VENDOR_RESUBMITTED",
            details=f"Vendor uploaded {len(files)} replacement document(s) and updated {len(updates)} field(s).",
        )
    )
    session.commit()

    if sync:
        await process_submission_pipeline(sub.id, session=session)
    else:
        background_tasks.add_task(process_submission_pipeline, sub.id)

    session.refresh(sub)
    return _build_detail(session, sub)


@router.post("/submissions/{submission_id}/review", response_model=SubmissionDetailRead)
def reviewer_override(
    submission_id: str,
    body: ReviewerDecisionRequest,
    session: Session = Depends(get_session),
):
    """Human-in-the-loop compliance override with immutable audit trail."""
    sub = session.get(VendorSubmission, submission_id)
    if not sub:
        raise HTTPException(status_code=404, detail="Submission not found")

    prev_status = sub.status
    sub.status = body.decision.value
    sub.reviewer_name = body.reviewer_name
    sub.reviewer_decision = body.decision.value
    sub.reviewer_notes = body.notes
    sub.reviewed_at = datetime.now(timezone.utc)
    sub.updated_at = datetime.now(timezone.utc)
    session.add(sub)
    session.add(
        AuditEvent(
            submission_id=sub.id,
            actor=body.reviewer_name,
            event_type="REVIEWER_OVERRIDE",
            details=(
                f"Reviewer '{body.reviewer_name}' changed status from '{prev_status}' "
                f"to '{body.decision.value}'. Notes: {body.notes}"
            ),
        )
    )
    session.commit()
    session.refresh(sub)
    return _build_detail(session, sub)


@router.get("/submissions/{submission_id}/documents/{doc_id}/download")
def download_document(
    submission_id: str,
    doc_id: str,
    session: Session = Depends(get_session),
):
    doc = session.get(VendorDocument, doc_id)
    if not doc or doc.submission_id != submission_id:
        raise HTTPException(status_code=404, detail="Document not found")
    path = Path(doc.file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="PDF file missing from storage")
    return FileResponse(path, media_type="application/pdf", filename=doc.filename)


@router.get("/metrics")
def get_dashboard_metrics(session: Session = Depends(get_session)):
    """Aggregate KPIs for the React procurement operations dashboard."""
    subs = session.exec(select(VendorSubmission)).all()
    total = len(subs)
    by_status = {"approved": 0, "pending": 0, "rejected": 0, "processing": 0}
    edge_case_counts: dict[str, int] = {}
    avg_risk = 0.0

    for s in subs:
        by_status[s.status] = by_status.get(s.status, 0) + 1
        avg_risk += s.risk_score
        for ec in s.edge_cases_triggered or []:
            edge_case_counts[ec] = edge_case_counts.get(ec, 0) + 1

    return {
        "total_submissions": total,
        "by_status": by_status,
        "approval_rate": round((by_status["approved"] / total) * 100, 1) if total else 0.0,
        "average_risk_score": round(avg_risk / total, 1) if total else 0.0,
        "edge_case_counts": edge_case_counts,
    }
