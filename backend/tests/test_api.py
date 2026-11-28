"""API integration tests for submission, resubmission remediation, reviewer override, and metrics."""

import json
from pathlib import Path

from app.services.demo_fixtures import build_text_pdf


def test_submit_incomplete_then_resubmit_to_approved(client, tmp_path: Path):
    tax_pdf = build_text_pdf(
        tmp_path / "w9.pdf",
        "IRS FORM W-9",
        [
            "Legal Name: Orion Robotics Inc.",
            "EIN: 46-7182930",
            "Country: US",
            "Authorized Signature: /s/ Ada Lovelace",
        ],
    )
    inc_pdf = build_text_pdf(
        tmp_path / "inc.pdf",
        "CERTIFICATE OF INCORPORATION",
        [
            "Entity Name: Orion Robotics Inc.",
            "Date of Incorporation: 2020-02-10",
        ],
    )
    bank_pdf = build_text_pdf(
        tmp_path / "bank.pdf",
        "BANK ACCOUNT VERIFICATION LETTER",
        [
            "Bank Name: Mercury Commercial Bank",
            "Account Holder Name: Orion Robotics Inc.",
            "Account Number: ******9921",
            "ABA Routing Number: 021000021",
        ],
    )

    payload = {
        "legal_name": "Orion Robotics Inc.",
        "trade_name": "Orion",
        "country": "US",
        "entity_type": "C-Corp",
        "incorporation_date": "2020-02-10",
        "registered_address": "100 Main St, Boston, MA 02110",
        "website": "https://orionrobotics.io",
        "contact_name": "Ada Lovelace",
        "contact_email": "ap@orionrobotics.io",
        "tax_id": "46-7182930",
        "tax_id_type": "EIN",
        "bank_account_holder": "Orion Robotics Inc.",
        "bank_name": "Mercury Commercial Bank",
        "account_number": "881029921",
        "routing_or_swift_or_ifsc": "021000021",
        "vendor_category": "Hardware",
        "expected_annual_spend_usd": 15000.0,
    }

    # Initial submission is missing bank_letter -> PENDING
    with open(tax_pdf, "rb") as f1, open(inc_pdf, "rb") as f2:
        resp = client.post(
            "/api/submissions?sync=true",
            data={
                "payload_json": json.dumps(payload),
                "slot_types_json": json.dumps(["tax_certificate", "incorporation_cert"]),
            },
            files=[
                ("files", ("w9.pdf", f1, "application/pdf")),
                ("files", ("inc.pdf", f2, "application/pdf")),
            ],
        )
    assert resp.status_code == 201
    data = resp.json()
    sub_id = data["id"]
    assert data["status"] == "pending"
    assert "bank_letter" in data["communication_body"]

    # Vendor uploads missing bank_letter -> APPROVED
    with open(bank_pdf, "rb") as f3:
        resub = client.post(
            f"/api/submissions/{sub_id}/resubmit?sync=true",
            data={"slot_types_json": json.dumps(["bank_letter"])},
            files=[("files", ("bank.pdf", f3, "application/pdf"))],
        )
    assert resub.status_code == 200
    resub_data = resub.json()
    assert resub_data["status"] == "approved"
    assert any(e["event_type"] == "VENDOR_RESUBMITTED" for e in resub_data["audit_events"])

    # Reviewer override + audit check
    rev = client.post(
        f"/api/submissions/{sub_id}/review",
        json={
            "reviewer_name": "Priya Nair",
            "decision": "pending",
            "notes": "Holding briefly for CFO threshold sign-off.",
        },
    )
    assert rev.status_code == 200
    assert rev.json()["status"] == "pending"
    assert rev.json()["reviewer_name"] == "Priya Nair"

    # Metrics endpoint
    metrics = client.get("/api/metrics")
    assert metrics.status_code == 200
    assert metrics.json()["total_submissions"] == 1

    # PDF download endpoint
    doc_id = resub_data["documents"][0]["id"]
    dl = client.get(f"/api/submissions/{sub_id}/documents/{doc_id}/download")
    assert dl.status_code == 200
    assert dl.headers["content-type"] == "application/pdf"


def test_health_and_demo_endpoints(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    hdata = health.json()
    assert hdata["status"] == "ok"
    assert hdata["database_backend"] == "sqlite"

    edge_cases = client.get("/api/demo/edge-cases")
    assert edge_cases.status_code == 200
    assert len(edge_cases.json()["edge_cases"]) >= 4

    presets = client.get("/api/demo/presets")
    assert presets.status_code == 200
    assert len(presets.json()["presets"]) == 7

    missing = client.get("/api/submissions/non-existent-id")
    assert missing.status_code == 404
