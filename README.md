# VendorGate

**Deterministic-first, audit-by-construction vendor onboarding and compliance engine.**

> **Core Principle:** *AI reads and writes; plain code decides.*  
> Every check resolves to three-valued logic (`PASS | FAIL | UNKNOWN`). Approval requires positive evidence — `UNKNOWN` is never treated as `PASS`.

**Live Deployment (Google Cloud Run):** https://vendorgate-app-64909564033.asia-south1.run.app

![VendorGate Architecture](./VendorGate_Architecture.png)

---

## Key Capabilities

- **10-Stage Live Pipeline (`S0`–`S9`):** Streams real-time progress over Server-Sent Events (SSE) from document intake (`S0`) and policy completeness (`S1`) through integrity probing (`S2`), extraction (`S3`), statutory validation (`S4`), cross-document reconciliation (`S5`), intelligence screening (`S6`), decisioning (`S7`), linted communications (`S8`), and lifecycle delta tracking (`S9`).
- **Pre-LLM Document Security & 3-Tier Extraction Ladder:**
  - **Integrity Guard (`S2`):** Strips hidden white/microscopic text layers and flags imperative prompt injections (`PROMPT_INJECTION_DETECTED`, `HIDDEN_TEXT_STRIPPED`) *before* any model sees the document.
  - **Tier A (Local Deterministic):** PyMuPDF native text extraction, label-semantics regexes, and checksum-verified token scanning (`GSTIN`, `PAN`, `IFSC`, `IBAN`, `EIN`, `DE VAT`, `ABA`) with zero API calls.
  - **Tier C (Local Offline ML):** RapidOCR (ONNX Runtime) for scanned images and `intfloat/multilingual-e5-small` for semantic document classification.
  - **Tier B (Multi-Provider LLM Gateway):** Health-weighted routing across NVIDIA NIM (`nemotron-3.5-super-vl-120b-a12b`), Google Gemini (`gemini-3-flash-preview`, `gemini-flash-lite-latest`), and Groq (`qwen3.8-27b`, `gpt-oss-120b`), with instant circuit-breaker failover on `429`/`503`/`404`.
- **Adversarial & Cross-Document Fraud Detection:**
  - **GSTIN vs. PAN Structural Contradiction (`R-IN-002`):** Validates that characters 3–12 of an Indian GSTIN match the submitted PAN card even when both pass independent checksums.
  - **Third-Party Payee & DBA Corroboration:** Catches beneficiary mismatches and unproven corporate trade names.
  - **Cytoscape Identity Graph:** Links new submissions to prior rejected entities via shared phone numbers, bank accounts, or tax identifiers.
- **Compliance & Governance Workbench:**
  - **What-If Simulator:** Adjust policy thresholds (e.g., name-match strictness, bank-letter age) and preview plain-English decision diffs live.
  - **Compare vs. Naive Baseline:** Proves side-by-side where naive regex/fuzzy pipelines approve exploits that VendorGate blocks.
  - **Chaos Monotonicity Grid:** Disabling Vision, Judge, or all AI in Pre-flight strictly increases or preserves friction — never weakens a safety decision.
  - **SHA-256 Audit Ledger & Decision Memo PDF:** Tamper-evident hash-chained event log with one-click chain verification and ReportLab executive PDF export.

---

## Quick Start

### 1. Local Development

**Prerequisites:** Python 3.11+, Node.js 18+

```powershell
# 1. Configure environment
cp .env.example .env
# Add your NVIDIA_API_KEY, GROQ_API_KEY, GEMINI_API_KEY_1 in .env

# 2. Backend setup & run
cd backend
python -m venv ..\.venv
..\.venv\Scripts\pip.exe install -r requirements.txt
..\.venv\Scripts\uvicorn.exe app.main:app --port 8000
```

In a second terminal (optional HMR dev server; otherwise FastAPI serves the built React app directly on `:8000`):

```powershell
cd frontend
npm install
npm run dev
```

Open **`http://localhost:8000`** (production bundle) or **`http://localhost:5173`** (Vite HMR).

### 2. Docker Compose

```bash
docker compose up --build
```

### 3. Google Cloud Run

```bash
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com
gcloud run deploy vendorgate-app \
  --source . \
  --region asia-south1 \
  --allow-unauthenticated \
  --port 8000 \
  --memory 2Gi \
  --cpu 2 \
  --min-instances 1 \
  --no-cpu-throttling \
  --timeout 900
```

---

## Verification & Testing

From `backend/`:

```powershell
# Unit, rule, golden scenario, chaos monotonicity, and ledger tests (221 tests)
..\.venv\Scripts\pytest.exe tests -q

# Static type checking (102 source files)
..\.venv\Scripts\mypy.exe app

# Linter
..\.venv\Scripts\ruff.exe check app tests --ignore E501
```

---

## Repository Structure

```text
├── backend/
│   ├── app/
│   │   ├── api/            # FastAPI routers (cases, runs SSE, scenarios, lab, rulebook, ledger)
│   │   ├── comms/          # Disclosure-aware email composer & safety linter
│   │   ├── core/           # Settings, SQLite DB, SHA-256 event log, simulated clock, PDF memo
│   │   ├── decision/       # Policy loader, three-valued decision engine, What-If simulator
│   │   ├── engine/         # S0-S9 stage runner & lifecycle delta engine
│   │   ├── extraction/     # Pre-LLM integrity probe, Tier A regex/token scan, Tier C RapidOCR
│   │   ├── gateway/        # Multi-provider LLM router, circuit breaker, cache & replay
│   │   ├── intel/          # Sanctions, registry stubs, Cytoscape identity graph
│   │   ├── naive/          # Naive regex/fuzzy baseline for side-by-side comparison
│   │   ├── reconcile/      # Cross-document & third-party payee reconcilers
│   │   ├── rules/          # Declarative rule catalog (common / IN / US / DE)
│   │   ├── stages/         # Pipeline stage implementations (s0_intake .. s9_lifecycle)
│   │   └── validators/     # Checksum & format validators (GSTIN, PAN, IFSC, IBAN, EIN, ABA)
│   ├── policies/           # Jurisdiction policy packs (YAML)
│   ├── providers.yaml      # Model slots & failover configuration (no secrets)
│   └── tests/              # 221 automated unit, scenario, replay, and chaos monotonicity tests
├── frontend/               # React 18 + TypeScript + Tailwind CSS + Vite SPA
├── data/                   # Reference datasets (IFSC, ISO legal forms, IBAN registry, watchlists)
├── fixtures/               # Synthetic scenario generator & replay cassettes
├── sample_invoices/        # Sample PDFs (clean, 2-PDF EC3 contradiction, prompt injection, etc.)
├── deploy/                 # Google Cloud Run & Compute Engine deployment assets + runbook
├── Dockerfile              # Multi-stage Node + Python production container
└── docker-compose.yml      # Local production-parity stack with Caddy
```
