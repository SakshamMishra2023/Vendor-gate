# Final stack, hosting, datasets and APIs (v2)

Status: decisions for implementation. Facts were checked on **30 Nov 2026** against vendor docs, the dataset repo and community/secondary sources. **Free-tier terms change often. Verify each at signup and record what you find in `data/MANIFEST.csv` or `docs/notes/`.**

What changed since the previous version:

1. **Google Cloud is the hosting target again**, but hosting is the **last step**. Everything is built and tested locally first.
2. **Data strategy rewritten.** The 15-item download list is cut to about 6 real downloads. Everything else is generated or hand-written (section 1).
3. **API pool updated** to the keys you actually hold: NVIDIA (vision), Grok/Groq (to confirm which), and two Gemini keys (section 2).
4. **Build tool is Antigravity** (agentic IDE). Rules for working with it are in the README.

---

## 1. Data strategy: download vs generate

### 1.1 The decision rule

> **Download what a rule reads. Generate what a scenario needs.**

- A **lookup that a rule consults** (IFSC table, sanctions list, legal-form table, IBAN lengths) must be real, because a fake table makes the rule meaningless and a reviewer can catch that.
- A **document, vendor, name pair or scenario** must be synthetic, because (a) the design forbids real people's documents, (b) every scenario needs a *planted* defect with known ground truth, and (c) real data cannot give you that.
- **Time-box every download to 30 minutes.** If it fights back (login, captcha, odd format), fall back to synthetic, set `origin=synthetic` in `MANIFEST.csv`, and move on. Say so honestly in the demo.

### 1.2 Verdict per dataset

| # | Dataset | Decision | Why |
|---|---|---|---|
| 1 | **IFSC branch data** (Razorpay open dataset) | **DOWNLOAD** | Public-domain dataset (code is MIT). Branch records carry a MICR field, but it is nullable, so **measure coverage on Day 1**. If coverage is low, R-IN-009 degrades as the design already says. Pin the release and record its date. |
| 2 | **Sanctions lists**: OFAC SDN, UN consolidated, EU consolidated | **DOWNLOAD** OFAC + UN first; EU only if its download works within the time-box | Real lists make "no hits against dated snapshots" credible. Keep file hash and date. **Also create `seeded_fictional/`** with 5-10 invented entries; every sanctions demo scenario uses these, never a real sanctioned name. |
| 3 | **ISO 20275 legal forms** (via GLEIF) | **DOWNLOAD** (one small CSV) | Core to suffix canonicalization. Add your own variants (Pvt., Private, G.m.b.H.) by hand. |
| 4 | **IBAN registry** (length/structure per country) | **TAKE FROM A LIBRARY** (`python-stdnum` or `schwifty`) and spot-check 5 countries against a second source | No download needed. |
| 5 | **Official blank forms**: IRS W-9, W-8BEN, W-8BEN-E | **DOWNLOAD** (3 small PDFs) | Real layout, tiny, authoritative. Fill with fictional data using a PDF form library. These are your "real-format specimens" for EC6. |
| 6 | **ISO 3166 countries, currencies, phone codes** | **TAKE FROM A LIBRARY** (`pycountry`) | Zero effort. |
| 7 | **GST state codes**, **PAN holder-type table** | **HAND-WRITE** (about 40 and 10 rows) | Tiny, stable, and writing them forces you to understand them. Cross-check against `python-stdnum` and one public page. |
| 8 | **PIN-to-state directory** | **HAND-WRITE a first-2-digit PIN prefix to state/circle table** (about 30 rows) and downgrade mismatches to **WARN** | The full directory is large and its licensing/freshness is unclear. A prefix table is enough for the demo. State the approximation plainly. |
| 9 | **Free-mail and disposable-mail domains** | **HAND-WRITE free-mail (about 30 domains)**; disposable list optional from a community repo | Only a WARN-level signal. |
| 10 | **GLEIF bulk LEI data** | **DROP the bulk file.** Optionally pull ~300 records through the GLEIF API for realistic alias pairs. | Very large; the matcher needs variation patterns, not volume. Generate pairs with Faker + suffix tables, labeled by family B. |
| 11 | **SEC EDGAR company data** | **DROP** | Synthetic US vendors are enough. Former-name pairs can be invented. |
| 12 | **Bundesbank bank-code directory** | **DROP for MVP** (optional later) | IBAN length + mod-97 + BIC country is enough. Drop R-DE bank-code-to-name consistency, or keep it as a WARN stub. |
| 13 | **US ABA routing directory** | **DROP** | The ABA checksum alone is enough. Institution lookup is optional. |
| 14 | **Layout specimens** (GST certificate, PAN card, incorporation certificate, cheque, Udyam, German VAT, Handelsregister, bank letters) | **GENERATE** with Jinja2 templates. Collect **at most 2 public layout references** (a cheque and a GST certificate) for the held-out set, with provenance noted. | Provenance of public specimens is often unclear. Generated docs have exact ground truth. |
| 15 | **Scan stress sets** (FUNSD, SROIE, RVL-CDIP) | **DROP** | The degradation ladder on your own documents covers this. Revisit only if time remains. |
| 16 | **Indian company names** | **GENERATE** (Faker `en_IN` + hand-made suffix/trade-word lists) | No open master needed. |

**Result: about 6 real downloads** (IFSC, OFAC/UN(/EU), ISO 20275, 3 IRS PDFs) **plus 3 library-provided tables**. Everything else is code or generation.

### 1.3 What you generate (the core of the data work)

Synthetic vendor documents (dev layouts and held-out layouts), degraded scans, about 300 labeled name pairs, scenario folders with `expected.json`, reply bundles, a seeded vendor master (30 vendors, 3 previously rejected: forged documents, sanctions, incomplete paperwork) and fictional watchlist entries.

Rules that still apply:
- Every synthetic document carries a small "SYNTHETIC TEST DATA" footer.
- Synthetic GSTINs/IBANs/ABAs are generated with the **public check algorithms** so they validate. Cross-check with the `python-stdnum` oracle in tests.
- Held-out layouts: different template author and different model family from the dev layouts; never inspect them while tuning extractors.
- Record `origin = downloaded | generated | hand-written` for every file in `MANIFEST.csv`.

### 1.4 Honest limitation to state in the interview

"Reference lookups are real and dated. All vendor documents are synthetic, with planted defects, because real vendor documents contain personal data and cannot carry ground truth."

---

## 2. API keys and slot assignment

### 2.1 Keys in hand

| Key | Provider | What I found (30 Nov 2026) | Use for |
|---|---|---|---|
| **NVIDIA** (vision) | build.nvidia.com / NIM, OpenAI-compatible endpoint | Free developer tier, **about 40 requests/minute**, hard-capped; NVIDIA staff say the cap cannot be raised on free accounts. Community reports initial credits can run out (about 1,000 mentioned). Terms point to prototyping/development use, not production. | **Q1 independent verifier** and a V1 fallback. Open-weight vision models; pick the model in the Day 1 benchmark. |
| **Gemini key #1** | Google AI Studio | Real free tier; Pro-class models have no free quota; some free-tier terms let Google use prompts to improve products outside UK/CH/EEA. Synthetic data only. | **V1 primary** (vision + JSON schema) and **T1 reasoner**. |
| **Gemini key #2** | Google AI Studio | Same | **Dev-time only**: generating synthetic documents and held-out layouts (family A). Do **not** use it to stack runtime quota on one provider; that is the pattern the design rejects. |
| **"Grok"** | **Confirm which one you have:** xAI Grok *or* Groq | These are different companies. xAI is credit-based; **Groq has a permanent free tier** (about 30 RPM and about 1,000 requests/day per model; Llama 4 Scout is available). | If **Groq**: T1 reasoner and W1 writer (fast). If **xAI Grok**: W1 writer and T1 fallback. Put the key in the matching variable (below). |

### 2.2 Model-family separation (label circularity rule)

| Task | Family | Key |
|---|---|---|
| Generate synthetic documents / layouts (dev time) | A = Google | Gemini #2 |
| Label name pairs (dev time) | B = NVIDIA-hosted open model | NVIDIA |
| Runtime borderline judge **T1** | C = Grok/Groq (not B, not A) | Grok/Groq |
| Runtime vision **V1** | Google | Gemini #1 |
| Runtime verifier **Q1** | NVIDIA-hosted open model (different family from V1) | NVIDIA |
| Writer **W1** | Grok/Groq, fallback Gemini #1, then template | |

Write this table into `fixtures/PROVENANCE.md`. Note: documents are *rendered from templates*, and a model only supplies the fictional content, so the V1 reader (Google) is not reading pixels its own family drew. Held-out layouts still guard against overfitting.

### 2.3 Environment variables (`.env.example`)

```
NVIDIA_API_KEY=
GEMINI_API_KEY_1=        # runtime V1/T1
GEMINI_API_KEY_2=        # dev-time generation only
GROQ_API_KEY=            # fill ONE of these two, depending on what you hold
XAI_API_KEY=
```

Rules: `.env` is git-ignored. **Never paste keys into chat, prompts or PROJECT.md.** An agentic IDE can read workspace files, so keep keys only in `.env`, never hard-code them, and rotate any key that ever lands in a prompt or commit.

### 2.4 Day 1 qualification gate (unchanged, now concrete)

For each provider/model: 30 golden calls on 3 synthetic documents; record schema validity, critical-field accuracy, p50/p95 latency, 429 rate, written limits and data terms. Pass bar: at least 3 passing for V1 and T1 combined across the pool, 2 for Q1 and W1. **Do not trust any list, including this one.** Model IDs go in `providers.yaml`, not in this document, because they rotate.

Budget math for rate limits: a happy-path run uses about 3 model calls, the hardest edge case about 10. With NVIDIA at ~40 RPM and Groq at ~30 RPM you are far inside limits; the risk is latency and schema failures, which the gateway handles.

### 2.4b Non-model APIs

All optional enrichment, **cut from MVP**: EU VAT (VIES), LEI lookup, RDAP domain age, real email send, uptime monitor. Build the adapter interface plus a cached/sandbox stub so the UI shows `SANDBOX`/`CACHED` honestly. Add a real call only if time remains after Step 4. The in-app inbox is the primary email path.

---

## 3. Hosting: local first, Google Cloud last

### 3.1 Sequence

```
1. LOCAL  : venv/Node dev servers while building; docker compose to prove packaging
2. GATE   : full local test + sanity check (README Step 5a)
3. DEPLOY : Google Cloud (Step 5b)
4. GATE   : post-deploy sanity check on the live URL (Step 5c)
```

Nothing cloud-specific is allowed to leak into the code. Cloud differences live in environment variables (`DATABASE_URL`, `STORAGE_BACKEND`, `LLM_MODE`) and `deploy/gcp/`.

### 3.2 Google Cloud: two ways to deploy the same image

| | **A. Compute Engine VM + docker compose + Caddy** | **B. Cloud Run + Cloud SQL + Cloud Storage** (design v2) |
|---|---|---|
| Matches local setup | **Identical** compose file | Needs a managed Postgres, a bucket and secret wiring |
| Always on | Yes | Only with min instances 1 and CPU always allocated |
| SSE streams | Simple (Caddy) | Verify request timeout and throttling |
| Credit burn | Low (small VM) | Higher (always-on instance plus managed database) |
| Effort | Low | Medium |
| **Recommendation** | **Default for deploy day** | Upgrade path if you want the "managed" story |

The trial credit (the design assumes **$300 for 90 days**, card required) is **not re-verified this session**. Confirm terms, eligible services and expiry in the billing console before relying on it, set budget alerts at 25/50/75%, and delete resources after the process ends.

### 3.3 Standby

- **Hot standby:** your laptop, same compose file, `LLM_MODE=REPLAY` if offline, optionally exposed with a Cloudflare Tunnel.
- **Cold standby:** dropped. Not needed with a local copy and a cloud VM.

### 3.4 Sizing and traps

- Start at 2 vCPU / 4 GB. Measure memory locally during Step 2 (OCR + embedder + app); if it fits in 2 GB, use a smaller VM.
- Server-Sent Events need proxy buffering off. Run a 10-minute stream test **locally through Caddy** before deploying.
- Documents and database must live on a volume (VM) or bucket/managed DB (Cloud Run). Never rely on container disk.
- Secrets: `.env` mode 600 on the VM, or Secret Manager on Cloud Run. Never in the image or repo.

---

## 4. Final technology stack

| Layer | Choice |
|---|---|
| Language / API | Python 3.12, FastAPI, Uvicorn, Pydantic v2, pydantic-settings, httpx (async), sse-starlette, orjson |
| Persistence | SQLAlchemy 2 + Alembic. SQLite locally and during all testing; Postgres 16 in the deployed environment via `DATABASE_URL`. Content-addressed filesystem store for documents. |
| Orchestration | Custom stage runner with event log and hash chain (no agent framework) |
| Documents | PyMuPDF, Pillow, OpenCV-headless |
| Local models | ONNX Runtime; RapidOCR-class OCR; fastembed-class small multilingual embedder, baked into the image. `LOCAL_MODELS=off` skips them for lean runs. |
| Matching | rapidfuzz, unidecode plus German umlaut map, ISO 20275 table |
| Crypto / tokens | stdlib hmac/hashlib, itsdangerous |
| Runtime PDFs | ReportLab (decision memo) |
| Dev-only tooling | Faker (en_IN, en_US, de_DE), python-stdnum (validator oracle), pypdf (fill official forms), Jinja2 + WeasyPrint or a headless browser (certificates), augmentation library (scan degradation), Hypothesis, pytest, pytest-asyncio, ruff, mypy |
| Frontend | React 18, Vite, TypeScript, Tailwind, shadcn/ui, TanStack Query, Zustand, React Router, react-pdf, Cytoscape.js, framer-motion |
| Packaging | Multi-stage Dockerfile; docker compose (dev, prod) |
| Edge / TLS | Caddy (deploy only) |
| CI/CD | GitHub Actions (tests on push); deploy step added at Step 5b |
| LLM access | Own gateway, OpenAI-compatible adapter for NVIDIA/Groq/xAI, Gemini adapter (native or OpenAI-compat endpoint; decide in the benchmark) |
| Observability | Structured JSON logs, in-app ledger, `/api/health` |
| Build environment | Antigravity for agentic implementation; local Docker for packaging checks |

---

## 5. Open items I could not verify

1. Google Cloud trial credit amount, duration, card requirement and which services draw from it.
2. Exact current Gemini free-tier request and token limits per model (the docs page did not render numbers in my search; read them in AI Studio).
3. Which of xAI Grok or Groq you hold, and the vision-capable model IDs on your NVIDIA key.
4. IFSC MICR coverage share in the pinned release (measure it).
5. Current download URLs and formats for OFAC, UN and EU lists (EU may need a token).
6. Whether your two Gemini keys belong to separate projects or one; terms apply per project.
7. Cloud Run request size and timeout limits if you choose option B.
