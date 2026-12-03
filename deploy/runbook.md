# VendorGate — Operations Runbook & Demo Guide

This document provides step-by-step instructions for running VendorGate locally, executing tests, running scenarios, and deploying to Google Cloud.

---

## 1. Local Quick-Start (Development & Verification)

### Prerequisites
- Python 3.11+ in `.venv`
- Node.js 18+ and npm in `frontend/`
- `.env` configured with your API keys (Google, NVIDIA, Groq) and secrets

### Option A: Direct Local Servers (Fastest for Testing)

#### 1. Start Backend API
Open PowerShell / Terminal 1:
```powershell
cd backend
..\.venv\Scripts\uvicorn.exe app.main:app --port 8000
```
FastAPI starts at `http://localhost:8000`.

#### 2. Start Frontend Dev Server (with HMR)
Open PowerShell / Terminal 2:
```powershell
cd frontend
npm run dev
```
Open **`http://localhost:5173`** in your browser.
Vite automatically proxies all `/api/...` calls to port 8000.

#### 3. Single-Port Production Mode (FastAPI serves built React frontend)
Because `frontend/dist` is built, you can also just run:
```powershell
cd backend
..\.venv\Scripts\uvicorn.exe app.main:app --port 8000
```
Open **`http://localhost:8000`** in your browser. Both the API and UI run on one single port!

---

## 2. Testing & Verification Checklist

Run these commands from the `backend/` directory:

```powershell
# 1. Run all 221 unit, scenario, and chaos monotonicity tests
..\.venv\Scripts\pytest.exe tests -q

# 2. Verify static type safety (0 errors across 102 source files)
..\.venv\Scripts\mypy.exe app

# 3. Verify code style and linter
..\.venv\Scripts\ruff.exe check app tests --ignore E501
```

---

## 3. Interactive Walkthrough of Key Features

When running at `http://localhost:5173` or `http://localhost:8000`:

1. **Live Run View (`/`):**
   - Select a scenario (e.g. `happy_in`, `ec1_beneficiary_mismatch`, or `ec6_poisoned_document`) and click **"Run Scenario"**.
   - Watch the 10-stage pipeline rail stream live with paced playback (550ms per stage).
   - Check the **Side-by-Side Evidence Workbench** showing submitted vs extracted values and discrepancy cards.
   - Click **"Verify Chain"** in the bottom ledger strip to mathematically verify the SHA-256 hash chain.

2. **Ops Dashboard (`/dashboard`):**
   - View the executive KPI strip (total cases, 62% auto-approval rate, under review, pending, median time).
   - Use preset views: *Needs My Action*, *Escalations*, *Expiring SLA*, *Rejected This Week*.
   - Filter by Status, Country, or Route.
   - Click any row to open that case file.

3. **Case File (`/cases/{caseId}`):**
   - **Summary Tab:** View decision card, coverage, and minimal remediation set ("What would change this decision") with *Simulate Reply* buttons.
   - **Evidence Tab:** Side-by-side evidence with masked identifiers (`••••3921`).
   - **Related Tab:** Interactive Cytoscape identity graph showing linked phone numbers, bank accounts, and prior rejected entities.
   - **What-If Drawer Tab:** Flip policy knobs (bank letter max age, name match threshold, third-party payee class) and see the instant plain-English diff.
   - **Compare Tab:** Side-by-side comparison proving that the legacy naive baseline would have approved the exploit while VendorGate caught it.
   - **Download Memo PDF:** Click to generate and download the executive one-page ReportLab PDF decision memo.

4. **Scenario Library (`/scenarios`):**
   - Browse all 11 scenarios with explicit attacker-intent lines.
   - Click **"Run All (Golden Suite)"** to execute the complete test suite in batch and view the live latency and matching scoreboard.

5. **Extraction Lab (`/lab`):**
   - Drag and drop any PDF or image (e.g. from `fixtures/scenarios/` or your own test files).
   - Inspect detected document type, Tier A/B/C badges, confidence, checksummed identifier tokens, and prompt injection integrity probes.

6. **Pre-flight & Chaos Grid (`/preflight`):**
   - Inspect system health, reference datasets, and configured providers.
   - Flip chaos switches (`All AI Off`, `Vision Off`, `Judge Off`, `Writer Off`) and audit the Monotonicity Matrix proving friction never decreased.
   - Advance the simulated clock by 7, 14, or 30 days.

---

## 4. Google Cloud Deployment

### Option A: Compute Engine VM (Recommended Default)
1. Create a 2 vCPU / 4 GB Ubuntu VM in GCP Compute Engine.
2. Clone repository to `/opt/vendorgate`.
3. Copy your `.env` to `/opt/vendorgate/.env`.
4. Run `docker compose up -d --build`.
5. Caddy automatically exposes the application on ports 80/443 with SSE buffering disabled.

### Option B: Cloud Run (Managed Serverless)
1. Build container image via Cloud Build:
   ```bash
   gcloud builds submit --tag gcr.io/PROJECT_ID/vendorgate:latest .
   ```
2. Deploy using `deploy/gcp/cloudrun/service.yaml`:
   ```bash
   gcloud run services replace deploy/gcp/cloudrun/service.yaml
   ```
