"""End-to-end tests verifying the happy path, incomplete/wrong doc, and all 4 non-trivial edge cases."""

import asyncio
from sqlmodel import select

from app.models import VendorSubmission
from app.services.demo_fixtures import seed_demo_scenarios


def test_all_seven_scenarios_and_edge_cases(session):
    seeded = asyncio.run(seed_demo_scenarios(session, reset=False))
    assert seeded == 7

    by_tag = {
        s.scenario_tag: s
        for s in session.exec(select(VendorSubmission)).all()
    }

    # 1. Happy path -> APPROVED
    happy = by_tag["happy_path_approved"]
    assert happy.status == "approved"
    assert happy.risk_score == 0
    assert happy.communication_body == ""

    # 2. Incomplete + Wrong Doc attached -> PENDING with explicit remediation instructions
    incomplete = by_tag["incomplete_wrong_doc"]
    assert incomplete.status == "pending"
    assert "bank_letter" in incomplete.communication_body
    assert "incorporation_cert" in incomplete.communication_body

    # 3. Edge Case 1A: Corroborated DBA -> PENDING (not rejected!)
    dba = by_tag["edge_case_1_dba_variance"]
    assert dba.status == "pending"
    assert "EDGE_CASE_1_DBA_VARIANCE" in dba.edge_cases_triggered

    # 4. Edge Case 1B: Uncorroborated Third-Party Bank Diversion -> REJECTED
    diversion = by_tag["edge_case_1_bank_diversion"]
    assert diversion.status == "rejected"
    assert "EDGE_CASE_1_BANK_DIVERSION" in diversion.edge_cases_triggered
    assert "Vanguard Offshore Clearing Ltd" in diversion.communication_body

    # 5. Edge Case 2: Cross-Vendor Shared Bank Account Collusion -> REJECTED
    shared_bank = by_tag["edge_case_2_shared_bank"]
    assert shared_bank.status == "rejected"
    assert "EDGE_CASE_2_SHARED_BANK_ACCOUNT" in shared_bank.edge_cases_triggered
    assert "Northstar Analytics Inc." in shared_bank.decision_summary or "Northstar Analytics Inc." in shared_bank.communication_body

    # 6. Edge Case 3: Tier-3 High Spend + New Entity + Free Email + Expired COI -> PENDING
    tier3 = by_tag["edge_case_3_tier3_expired"]
    assert tier3.status == "pending"
    assert "EDGE_CASE_3_SPEND_TIER_COMPLIANCE" in tier3.edge_cases_triggered
    assert "expired" in tier3.communication_body.lower()

    # 7. Edge Case 4: Scanned Image-Only PDF + Country/IBAN/Tax Mismatch -> REJECTED
    ocr_conflict = by_tag["edge_case_4_scanned_ocr_conflict"]
    assert ocr_conflict.status == "rejected"
    assert "EDGE_CASE_4_SCANNED_OCR_CROSS_FIELD" in ocr_conflict.edge_cases_triggered
