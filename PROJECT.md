# PROJECT.md — VendorGate Implementation Brief

> **Core Principle:** AI reads and writes; plain code decides. Every check is `PASS / FAIL / UNKNOWN`. Approval needs positive evidence. `UNKNOWN` is never `PASS`.

This document is the implementation brief for VendorGate (PS-2: Vendor Onboarding) derived from `VendorGate_Phase2_Architecture_Design.pdf` (Final Design v2), `STACK_HOSTING_DATA_APIS.md`, and `README.md`.

---

## 1. Non-Negotiable Architecture Laws (Do-Not List)

1. **No model ever produces a status.** `APPROVED / PENDING / REJECTED` (and internal `UNDER REVIEW`) come solely from `DecisionEngine.decide()` over typed `Finding` and `CheckResult` objects and a versioned YAML policy pack.
2. **Asymmetric authority.** AI can add friction (escalate to `HOLD`, request a document via `FIX`), never remove a deterministic failure or unlock approval.
3. **UNKNOWN is never treated as PASS.** Three-valued logic everywhere (`PASS | FAIL | UNKNOWN`). `UNKNOWN` from an AI-dependent check maps to a class at least as strict as that check's worst AI verdict (monotonicity guarantee).
4. **No server-side `sleep()` for UI pacing.** Real durations are measured and emitted in events. Paced playback is strictly a client-side queue in Zustand with a real-time toggle.
5. **No raw bank numbers or tax IDs in logs or post-extraction prompts.** Judgment (`T1`) and writing (`W1`) stages receive masked tokens (`[ACCT_1]`, `••••3921`). Only `S3` extraction reads digits, and `S4` validates them deterministically.
6. **Least-privilege prompting & pre-decided disclosure.** `S8` `Communicator.plan()` assigns `SPECIFIC | GENERIC | SILENT` deterministically *before* `W1` runs. `W1` never sees `SILENT` items or internal details of `GENERIC` items. A deterministic linter validates every email.
7. **No state held only in memory.** All run state, events, findings, chaos toggles, simulated clock, and LLM cache live in SQLite (local) / Postgres (deployed). Refreshing the browser or restarting the server mid-case must not lose state.
8. **No `localStorage` dependence** for anything the demo needs.
9. **No keys in repo, images, prompts, or logs.** Secrets live exclusively in `.env` locally (never committed).
10. **Model-family separation.** Family A (`GEMINI_API_KEY_2`, dev-time only) generates synthetic docs/layouts; Family B (`NVIDIA_API_KEY`) labels name pairs; Family C (`GROQ_API_KEY` or `XAI_API_KEY`) acts as runtime `T1` judge. Runtime `V1` (`GEMINI_API_KEY_1`) and `Q1` (`NVIDIA_API_KEY`) must be different model families.

---

## 2. Core Contracts (`backend/app/models/contracts.py`)

All stages, rules, gateway calls, decisions, and communications build against these Pydantic v2 contracts:

- `EvidenceRef`: `source` (`form | doc:<slot> | registry:<name> | graph`), `doc_id`, `page`, `bbox`, `snippet`, `confidence`
- `CheckResult`: `rule_id`, `outcome: Literal["PASS", "FAIL", "UNKNOWN"]`, `measured: dict`, `evidence: list[EvidenceRef]`, `required: bool`, `ai_dependent: bool`, `reason_plain: str`
- `Finding`: `code`, `klass: Literal["BLOCK", "HOLD", "FIX", "WARN", "INFO"]`, `disclosure: Literal["SPECIFIC", "GENERIC", "SILENT"]`, `evidence: list[EvidenceRef]`, `remediation: str | None`, `reason_plain: str`, `params_used: dict`
- `@rule(id, stage, jurisdictions, plain, on_fail, disclosure, required)`: decorator registering metadata + callable in `RuleRegistry` (powers both execution and `/api/rulebook`).
- `Stage(Protocol)`: `name: str`, `reads: set[str]`, `writes: set[str]`, `async def run(self, ctx: RunContext, emit: Emit) -> StageResult`.
- `LLMGateway.call(slot, schema, inputs, *, critical=False) -> LLMResult`: returns `data`, `provider`, `model`, `mode (LIVE|CACHED|REPLAY)`, `latency_ms`, `validated`, `attempts`.
- `DecisionEngine.decide(findings, checks, policy) -> Decision`: pure function returning `status`, `route`, `risk_band`, `coverage`, `remediation_set`, `reason_cards`, `policy_hash`, `engine_version`.
- `Communicator`: `plan(decision, findings) -> CommunicationPlan`, `async compose(plan) -> Email`, `lint(email, plan) -> LintReport`.

---

## 3. Milestone Specs & Acceptance Gates

### Step 1 — Foundations and Data (M0 + M1)
- **Scope:**
  - `PROJECT.md`, `fixtures/PROVENANCE.md`, `.env.example`, `backend/providers.yaml`, `Makefile`
  - Reference data in `data/reference/` (library-derived IBAN registry + ISO 3166 countries; hand-written India GST state codes, PAN holder types, PIN prefixes, free-mail domains, US EIN prefixes, legal-form variants; fictional watchlist; 30-vendor seeded master) + `data/MANIFEST.csv`
  - Settings (`pydantic-settings`), SQLAlchemy 2 ORM + Alembic migrations (SQLite local / Postgres prod), content-addressed filesystem object store, HMAC & signed token security, simulated clock
  - Append-only event log with SHA-256 hash chain (`hash = SHA256(prev_hash + canonical_event_json)`) + `verify_chain(case_id)`
  - Custom async `StageRunner` (~300 lines) with DB-backed run state and a dummy 3-stage pipeline for M1 verification
  - LLM Gateway skeleton (`V1`, `Q1`, `T1`, `W1`, `O1`, `A1` slots): OpenAI-compat + Gemini adapters, health-weighted router, circuit breaker, hedged requests, two-layer schema+semantic validation, DB cache, cassette replay, chaos switch
  - Provider qualification benchmark script (`scripts/bench_providers.py`)
  - FastAPI app with SSE (`sse-starlette`, `Last-Event-ID` + `?after=seq` + poll fallback), `/api/ledger/verify/{case_id}`, `/api/health`, `/api/chaos`, `/api/dev/dummy-run`
  - React 18 + Vite + TypeScript + Tailwind UI shell with Zustand paced-playback queue, real-time toggle, mode badge (`LIVE/CACHED/REPLAY`), and Verify-chain button
- **Gate:** Dummy 3-stage run streams live over SSE to the UI, survives browser refresh mid/post-run, and Verify-chain returns green. Benchmark table generated; at least 3 provider/model combinations pass V1/T1 gates (once API keys are supplied in `.env`).

### Step 2 — Evidence Engine and Fixtures (M2)
- **Scope:** All deterministic validators (`gstin`, `pan`, `cin`, `ifsc`, `iban`, `bic`, `aba`, `ein`, `vat_de`, `commercial_reg_de`, `account_in`) with >=10 valid + >=10 invalid golden vectors each + `python-stdnum` oracle tests + Hypothesis property tests; `S0` intake & canonicalization; `S1` policy loader & completeness gate; `S2` document triage (text probe, keyword/layout classification, embedder/T1 fallback, hidden/white/tiny/off-page text integrity detection + stripping); `S3` extraction Tiers A/B/C with token scan first, cross-source agreement on critical fields, cheque checks; test-data factory v1 (Jinja2 synthetic docs, scan degradation ladder rungs 0–5, scenario folders).
- **Gate:** Validator suite 100% green against oracle; poisoned PDF (`EC6`) flagged & stripped before any model call; extraction ladder v0 runs.

### Step 3 — Judgment, Decision, Communication, Lifecycle (M3 + M4)
- **Scope:** `S5` reconcilers (entity-type-aware name matching with 300-pair calibrated bands, address, cross-border, freshness, declared-vs-observed, bank cross-source); `S6` sanctions screening, sandbox registry adapters (`SANDBOX` badge), identity graph with reason-code rule (`FORGED_DOCUMENTS`/`SANCTIONS` -> `BLOCK`, others -> `HOLD`), symmetric-delete near-match bank fingerprints; `S7` pure `DecisionEngine` + YAML policy packs (`IN`, `US`, `DE`) + full `@rule` catalog; `S8` deterministic `CommunicationPlan` + `W1` composer with template fallback + strict linter; `S9` delta engine, incremental recompute, magic-link vendor reply page (`/vendor/reply?token=...`), human overrides (mandatory reason, second approver for HOLD), simulated clock SLA reminders/expiry.
- **Gate:** Golden scenario suite (8 happy variants + `EC1`–`EC6`) passes in `REPLAY` mode; `EC5` flips both ways via `Simulate reply`; linter blocks seeded leaky emails.

### Step 4 — UI and Differentiators (M5 + M6 + M8)
- **Scope:** Full Live Run View (pipeline rail, side-by-side evidence workbench, provisional brief, ledger strip), Ops Dashboard (KPI strip, filters, 3 preset views), Case File (all 10 tabs including What-if drawer, Compare naive-vs-VendorGate, Related Cytoscape graph), Rulebook, Scenario Library (with attacker-intent lines & golden-suite button), Pre-flight (with live chaos monotonicity grid), Extraction Lab, Vendor Reply page; clickable counterfactuals, linter panel, replay play button, measured rounds-to-approval, one-page `memo.pdf` (ReportLab).
- **Gate:** Non-author can run any scenario unaided; chaos monotonicity grid shows friction never decreased; What-if flips `EC1` live.

### Step 5 — Verify, Ship, Sanity-Check (M7)
- **Scope:** Local full test (`make test`, `make preflight`), LIVE scenario runs & cassette refresh, extraction ladder table saved, Docker packaging & local Caddy 10-min SSE stream test, then GCP deployment and live sanity checks.
