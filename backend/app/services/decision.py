"""Decision engine: converts validation checks into Approved/Pending/Rejected + vendor communication."""

from __future__ import annotations

from dataclasses import dataclass

from app.models import CheckSeverity, SubmissionStatus, VendorSubmission
from app.services.validation import CheckResult


@dataclass
class DecisionOutcome:
    status: str
    risk_score: int
    risk_tier: str
    decision_summary: str
    edge_cases_triggered: list[str]
    communication_subject: str
    communication_body: str


SEVERITY_WEIGHTS: dict[str, int] = {
    CheckSeverity.PASS.value: 0,
    CheckSeverity.INFO.value: 0,
    CheckSeverity.WARNING.value: 10,
    CheckSeverity.ACTION_REQUIRED.value: 25,
    CheckSeverity.CRITICAL_REJECT.value: 55,
}


def evaluate_decision(
    submission: VendorSubmission,
    checks: list[CheckResult],
) -> DecisionOutcome:
    """Apply deterministic business rules to determine final status, risk score, and comms."""
    critical = [c for c in checks if c.severity == CheckSeverity.CRITICAL_REJECT.value]
    action_req = [c for c in checks if c.severity == CheckSeverity.ACTION_REQUIRED.value]
    warnings = [c for c in checks if c.severity == CheckSeverity.WARNING.value]

    raw_score = sum(SEVERITY_WEIGHTS.get(c.severity, 0) for c in checks)
    risk_score = min(100, raw_score)

    if risk_score >= 70 or critical:
        risk_tier = "critical" if critical else "high"
    elif risk_score >= 30:
        risk_tier = "medium"
    else:
        risk_tier = "low"

    edge_cases = sorted({c.edge_case_code for c in checks if c.edge_case_code})

    if critical:
        status = SubmissionStatus.REJECTED.value
        reasons = "; ".join(c.message for c in critical[:3])
        summary = (
            f"REJECTED ({len(critical)} critical risk signal(s)): {reasons}"
        )
        subject = f"[Action Required — Rejected] Vendor Onboarding {submission.reference_code} ({submission.legal_name})"
        bullet_lines = "\n".join(f"• [{c.field}] {c.message}" for c in critical + action_req)
        body = (
            f"Dear {submission.contact_name or submission.legal_name} Team,\n\n"
            f"Thank you for submitting your vendor onboarding application ({submission.reference_code}). "
            f"Our automated compliance and fraud verification review could not approve this submission due to the following critical issue(s):\n\n"
            f"{bullet_lines}\n\n"
            f"If you believe this is an error (for example, an authorized parent/DBA banking arrangement), "
            f"please reply with official supporting documentation or contact Procurement Compliance citing {submission.reference_code}.\n\n"
            f"Regards,\nVendor Onboarding & Risk Compliance Team"
        )
    elif action_req:
        status = SubmissionStatus.PENDING.value
        reasons = "; ".join(c.message for c in action_req[:3])
        summary = (
            f"PENDING ({len(action_req)} item(s) requiring vendor follow-up or review): {reasons}"
        )
        subject = f"[Information Needed] Vendor Onboarding {submission.reference_code} ({submission.legal_name})"
        bullet_lines = "\n".join(f"• [{c.field}] {c.message}" for c in action_req)
        body = (
            f"Dear {submission.contact_name or submission.legal_name} Team,\n\n"
            f"Your vendor onboarding application ({submission.reference_code}) is currently PENDING. "
            f"To complete verification and enable payments, please provide or clarify the following item(s):\n\n"
            f"{bullet_lines}\n\n"
            f"You can upload corrected PDFs directly via the vendor portal using reference {submission.reference_code}.\n\n"
            f"Regards,\nVendor Onboarding & Procurement Operations"
        )
    else:
        status = SubmissionStatus.APPROVED.value
        note = f" ({len(warnings)} advisory note(s))" if warnings else ""
        summary = (
            f"APPROVED: All completeness, format checksums, document extractions, and cross-field "
            f"fraud checks passed{note}."
        )
        subject = f"[Approved] Vendor Onboarding Complete — {submission.reference_code}"
        body = ""

    return DecisionOutcome(
        status=status,
        risk_score=risk_score,
        risk_tier=risk_tier,
        decision_summary=summary,
        edge_cases_triggered=edge_cases,
        communication_subject=subject,
        communication_body=body,
    )
