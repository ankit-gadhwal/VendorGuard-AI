"""Async FastAPI pipeline orchestrator: Extraction -> Validation -> Decision -> Audit Log."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlmodel import Session, select

from app.db import engine
from app.models import (
    AuditEvent,
    SubmissionStatus,
    ValidationCheck,
    VendorDocument,
    VendorSubmission,
)
from app.services.decision import evaluate_decision
from app.services.extraction import extract_pdf_content
from app.services.llm_extractor import (
    extract_document_structured,
    generate_llm_insights_and_message,
)
from app.services.validation import run_validation_engine

logger = logging.getLogger(__name__)


def _add_audit(
    session: Session,
    submission_id: str,
    actor: str,
    event_type: str,
    details: str,
    metadata: dict | None = None,
) -> None:
    session.add(
        AuditEvent(
            submission_id=submission_id,
            actor=actor,
            event_type=event_type,
            details=details,
            metadata_json=metadata or {},
        )
    )


async def process_submission_pipeline(submission_id: str, session: Session | None = None) -> None:
    """
    Execute the full onboarding pipeline for a submission.

    Can run inside a FastAPI BackgroundTask (creating its own Session) or with an
    injected Session (for synchronous test runs).
    """
    owns_session = session is None
    if owns_session:
        session = Session(engine)

    assert session is not None
    try:
        submission = session.get(VendorSubmission, submission_id)
        if submission is None:
            logger.error("Submission %s not found for pipeline processing.", submission_id)
            return

        submission.status = SubmissionStatus.PROCESSING.value
        submission.updated_at = datetime.now(timezone.utc)
        session.add(submission)
        _add_audit(
            session,
            submission_id,
            actor="pipeline",
            event_type="PIPELINE_STARTED",
            details="Started asynchronous document extraction and validation pipeline.",
        )
        session.commit()

        # 1. Document Extraction (PyMuPDF + OCR + LLM/Regex)
        documents = session.exec(
            select(VendorDocument).where(VendorDocument.submission_id == submission_id)
        ).all()

        for doc in documents:
            pdf_res = extract_pdf_content(doc.file_path)
            doc.sha256_hash = pdf_res.sha256_hash
            doc.file_size_bytes = pdf_res.file_size_bytes
            doc.page_count = pdf_res.page_count
            doc.extraction_method = pdf_res.extraction_method
            doc.ocr_confidence = pdf_res.ocr_confidence
            doc.raw_text = pdf_res.raw_text

            if pdf_res.raw_text.strip():
                structured = await extract_document_structured(pdf_res.raw_text, doc.slot_type)
                doc.detected_doc_type = str(structured.get("detected_doc_type") or "unknown")
                doc.extracted_fields = structured
            else:
                doc.detected_doc_type = "unreadable"
                doc.extracted_fields = {"error": pdf_res.error or "No extractable text"}

            session.add(doc)
            _add_audit(
                session,
                submission_id,
                actor="extractor",
                event_type="DOCUMENT_EXTRACTED",
                details=(
                    f"Processed '{doc.filename}' (slot={doc.slot_type}) via {doc.extraction_method}; "
                    f"classified as '{doc.detected_doc_type}' (confidence={doc.ocr_confidence:.0%})."
                ),
                metadata={
                    "document_id": doc.id,
                    "method": doc.extraction_method,
                    "detected_doc_type": doc.detected_doc_type,
                    "sha256": doc.sha256_hash,
                },
            )
        session.commit()

        # Clear prior validation checks (supports re-runs after resubmission)
        old_checks = session.exec(
            select(ValidationCheck).where(ValidationCheck.submission_id == submission_id)
        ).all()
        for oc in old_checks:
            session.delete(oc)
        session.commit()

        # 2. Validation Engine (Completeness, Formats, Consistency, 4 Edge Cases)
        check_results = run_validation_engine(submission, documents, session)
        for cr in check_results:
            session.add(
                ValidationCheck(
                    submission_id=submission_id,
                    rule_id=cr.rule_id,
                    category=cr.category,
                    severity=cr.severity,
                    field=cr.field,
                    expected=cr.expected,
                    actual=cr.actual,
                    message=cr.message,
                    evidence=cr.evidence,
                    edge_case_code=cr.edge_case_code,
                )
            )
        _add_audit(
            session,
            submission_id,
            actor="validator",
            event_type="VALIDATION_COMPLETED",
            details=f"Executed {len(check_results)} validation rules.",
        )
        session.commit()

        # 3. Decision Engine + Optional LLM Reasoning/Comms Polish
        outcome = evaluate_decision(submission, check_results)
        llm_output = await generate_llm_insights_and_message(
            submission_snapshot={
                "reference_code": submission.reference_code,
                "legal_name": submission.legal_name,
                "trade_name": submission.trade_name,
                "country": submission.country,
                "tax_id": submission.tax_id,
                "bank_account_holder": submission.bank_account_holder,
                "expected_annual_spend_usd": submission.expected_annual_spend_usd,
            },
            checks=[
                {
                    "rule_id": c.rule_id,
                    "severity": c.severity,
                    "field": c.field,
                    "message": c.message,
                    "edge_case_code": c.edge_case_code,
                }
                for c in check_results
            ],
            status=outcome.status,
            default_subject=outcome.communication_subject,
            default_body=outcome.communication_body,
        )

        submission.status = outcome.status
        submission.risk_score = outcome.risk_score
        submission.risk_tier = outcome.risk_tier
        submission.decision_summary = (
            llm_output.get("executive_summary") or outcome.decision_summary
        )
        submission.edge_cases_triggered = outcome.edge_cases_triggered
        submission.communication_subject = llm_output.get(
            "communication_subject", outcome.communication_subject
        )
        submission.communication_body = llm_output.get(
            "communication_body", outcome.communication_body
        )
        submission.llm_insights = {
            "provider": llm_output.get("provider"),
            "risk_highlights": llm_output.get("risk_highlights", []),
        }
        submission.processed_at = datetime.now(timezone.utc)
        submission.updated_at = datetime.now(timezone.utc)
        session.add(submission)

        _add_audit(
            session,
            submission_id,
            actor="decision_engine",
            event_type="DECISION_RENDERED",
            details=f"Final status: {outcome.status.upper()} | Risk Score: {outcome.risk_score}/100 ({outcome.risk_tier}).",
            metadata={
                "status": outcome.status,
                "risk_score": outcome.risk_score,
                "edge_cases": outcome.edge_cases_triggered,
            },
        )
        session.commit()
    except Exception as exc:  # pragma: no cover - defensive error capture
        logger.exception("Pipeline failed for %s: %s", submission_id, exc)
        submission = session.get(VendorSubmission, submission_id)
        if submission:
            submission.status = SubmissionStatus.PENDING.value
            submission.decision_summary = f"Processing error requiring manual review: {exc}"
            session.add(submission)
            _add_audit(
                session,
                submission_id,
                actor="pipeline",
                event_type="PIPELINE_ERROR",
                details=str(exc),
            )
            session.commit()
    finally:
        if owns_session:
            session.close()
