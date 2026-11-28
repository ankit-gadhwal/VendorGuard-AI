# VendorVerify AI — Automated Vendor Onboarding & Risk Platform

End-to-end vendor onboarding automation that transforms unstructured vendor forms and PDF attachments into transparent **`approved`**, **`pending`**, or **`rejected`** decisions with full rule-level reasoning, actionable vendor follow-up messages, and an immutable audit trail.

## Architecture & Tech Stack

- **Backend**: Python 3.13 + FastAPI (async processing pipeline via `BackgroundTasks` + synchronous `?sync=true` option)
- **Database**: PostgreSQL + SQLModel (automatically falls back to local SQLite when `DATABASE_URL` is not PostgreSQL)
- **Document Extraction**: PyMuPDF (`fitz`) text layer extraction + automatic high-DPI rasterization & **RapidOCR** (`rapidocr-onnxruntime`) for image-only scanned PDFs
- **AI / LLM Layer**: Groq (`llama-3.3-70b-versatile`), OpenAI-compatible, or Gemini API for structured PDF field extraction, risk summaries, and vendor communication drafting — with a full deterministic regex/template engine when no API key is configured
- **Validation & Decision Engine**: Python rule engine covering completeness, country-aware tax IDs (US EIN, India GSTIN/PAN, UK VAT/UTR, DE VAT, CA BN, SG UEN, AE TRN), banking checksums (ISO 13616 IBAN MOD-97, US ABA mod-10, India IFSC), cross-document entity matching, and 4 non-trivial edge cases
- **Frontend Dashboard**: React 18 + Vite + Lucide Icons
- **Deployment**: Docker Compose (`postgres` + `backend` + `frontend/nginx`) & `render.yaml` Blueprint

## Non-Trivial Edge Cases Implemented

1. **Edge Case 1A & 1B — Corroborated DBA Variance vs. Third-Party Bank Diversion (`EDGE_CASE_1_DBA_VARIANCE` / `EDGE_CASE_1_BANK_DIVERSION`)**:
   Strips legal entity suffixes and checks for explicit `d/b/a` / parent-subsidiary clauses corroborated by Tax ID across documents. Legitimate DBAs route to **Pending** for DBA sign-off instead of false-positive rejection; uncorroborated unrelated bank holders trigger **Rejected** (`CRITICAL PAYMENT FRAUD RISK`).
2. **Edge Case 2 — Cross-Vendor Shared Bank Account Collusion (`EDGE_CASE_2_SHARED_BANK_ACCOUNT`)**:
   Queries across all historical vendor records in the database. Even if a submission looks clean in isolation, sharing a bank account/IBAN with a different legal entity triggers **Rejected** (`CROSS-VENDOR FRAUD SIGNAL`) to stop shell-vendor collusion.
3. **Edge Case 3 — Dynamic Spend-Tier Escalation & Expired Compliance Docs (`EDGE_CASE_3_SPEND_TIER_COMPLIANCE`)**:
   Applies risk-tiered policies based on `expected_annual_spend_usd`: Tier-3 vendors (`>= $100k`) require corporate email domains, `>= 180` days incorporation age, and valid non-expired liability insurance certificates.
4. **Edge Case 4 — Image-Only Scanned PDFs + Subtle Cross-Field Country/IBAN/Tax Conflicts (`EDGE_CASE_4_SCANNED_OCR_CROSS_FIELD`)**:
   Automatically falls back to PyMuPDF rasterization + RapidOCR on scanned PDFs, enforces OCR confidence thresholds, validates IBAN MOD-97 & country prefixes, and catches subtle mismatches (e.g., UK vendor submitting a German IBAN or US EIN inside a scanned tax PDF, or Indian GSTIN state code contradicting the registered address).

## Running Locally

### Backend (Python + `uv`)
```bash
cd backend
uv sync
.venv/Scripts/uvicorn app.main:app --reload --port 8000   # Windows
# or: .venv/bin/uvicorn app.main:app --reload --port 8000 # Linux/macOS
```

### Frontend (React + Vite)
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. On first startup, the backend seeds 7 curated vendor onboarding scenarios (including real generated PDFs and scanned image-only OCR PDFs).

### Docker Compose (PostgreSQL + Backend + Frontend)
```bash
docker compose up --build
```
Open `http://localhost:3000`.

### Running Tests
```bash
cd backend
.venv/Scripts/python.exe -m pytest -v
```
