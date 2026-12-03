# Final stack, hosting, datasets and APIs

Status: decisions for implementation. Facts about free tiers were checked on 29 Nov 2026 against vendor documentation and secondary articles. **Free-tier terms change often. Verify each at signup and write what you find into `data/MANIFEST.csv` or `docs/notes/`.**

---

## 1. Hosting (Cloud Run is out)

### 1.1 What I found

| Option | What it gives | Card? | Always on? | Verdict |
|---|---|---|---|---|
| **AWS Free plan** (new accounts only) | Up to $200 credits ($100 at signup, up to $100 more for exploring services), for up to 6 months or until credits run out; then the account closes (data kept 90 days). Cannot be extended. | Expect yes (identity). Verify. | Yes (a VM does not sleep) | **Primary.** One EC2 VM runs the whole stack. Verify which instance types the Free plan allows. You need at least 2 GB RAM, ideally 4 GB. |
| **Azure free account** | $200 credit for 30 days, plus limited 12-month services and always-free services (per Microsoft summaries). | Yes | Yes | **Alternate primary.** The 30-day window matches a one-month demo. |
| **Oracle Cloud Always Free** | Arm VM allowance was cut from 4 OCPU / 24 GB to **2 OCPU / 12 GB** (reported effective 15 Jun 2026). Also 2 small AMD VMs. A 30-day trial credit exists on signup. Idle instances can be reclaimed (CPU p95 below 20% over 7 days). | Yes plus phone | Yes | **Alternate.** Free for as long as you keep it busy, but Arm capacity can be unavailable in some regions and the setup is fiddlier. |
| **Render free web service** | 750 instance hours per month; no card for free web services; spins down after 15 minutes idle; small RAM (typically 512 MB); free disk is ephemeral. | No | No (cold start) | **Cold standby only**, using the lean build (`LOCAL_MODELS=off`). Warm it before an interview. |
| **Railway** | A $5 trial for 30 days, then about $1/month credit (per a competitor's comparison page; verify). | Verify | Yes during the trial | **Optional** for the one-month demo window if you want push-to-deploy with no server admin. |
| **Hugging Face Spaces** | Free CPU hardware (2 vCPU, 16 GB, sleeps after 48 h), but the current docs say creating a compute Space (Docker or Gradio) requires a paid plan; static Spaces are free. | Verify | No | **Skip** unless you already have a paid plan. |
| **Koyeb** | One article says a card with a $29 hold has been required since Feb 2026. | Reportedly yes | Reportedly no sleep | **Skip** (unverified, card friction). |
| **Fly.io** | No free tier since Oct 2024 (per a secondary source). | Yes | n/a | **Skip.** |
| **Laptop + Cloudflare Tunnel** | Free HTTPS URL to the app on your machine. Quick tunnels give random URLs; a stable named URL needs a domain on Cloudflare. | No | While your laptop runs | **Hot standby** for the interview. |
| **Vercel / Netlify** | Static frontends and serverless only. | No | n/a | Not for this backend. |

### 1.2 Recommended topology

```
PRIMARY      AWS EC2 (Docker Compose: caddy + app + postgres), always on, HTTPS
HOT STANDBY  your laptop: docker compose + tunnel, LLM_MODE=REPLAY if offline
COLD STANDBY Render free, lean build (LOCAL_MODELS=off, SQLite seeded at boot)
```

All three run the same image and the same compose file, switched by environment variables. If AWS signup is blocked, swap in Azure or Oracle using `deploy/<provider>/`.

### 1.3 Making it look impressive for $0

- HTTPS with Caddy (automatic certificates). Use a free wildcard-DNS hostname such as `<ip>.sslip.io`, or a cheap custom domain if you want a clean name (optional, a few dollars a year). Verify certificate rate limits if you use a shared wildcard domain.
- A built-in **Architecture page** in the UI (animated pipeline), the FastAPI `/docs` page, a health dot in the header, and a public repository with a README, CI badge and the demo video.
- GitHub Actions: tests on every push; on tag, build the image, push to the free container registry, deploy to the VM over SSH. Show the green pipeline if asked about reliability.
- A free uptime monitor pinging `/api/health` (also keeps the cold standby warm). Verify the free plan limits.
- Postgres in a container with a volume and a nightly dump to the VM disk; restart policy `unless-stopped`.

### 1.4 Sizing and traps

- Start at 2 vCPU and 4 GB if allowed (local OCR + embedder + app). Measure memory on Day 2; if it fits in 2 GB, use the smaller VM.
- Put credit alarms in place (budget alert) even though the Free plan is designed not to bill. Delete the VM after the process ends.
- Server-Sent Events need proxy buffering off. Caddy streams by default; verify with a 10-minute stream test on Day 2.
- Do not put anything you need on the cold standby's disk; it is ephemeral.

---

## 2. Final technology stack

| Layer | Final choice |
|---|---|
| Language / API | Python 3.12, FastAPI, Uvicorn, Pydantic v2, pydantic-settings, httpx (async), sse-starlette, orjson |
| Persistence | SQLAlchemy 2 + Alembic. **Postgres 16 in a container** (prod), SQLite (dev and cold standby) via `DATABASE_URL`. Filesystem volume for documents (content-addressed). |
| Orchestration | Custom stage runner with event log and hash chain (no agent framework) |
| Documents | PyMuPDF (text, boxes, hidden-text spans, rasterize), Pillow, OpenCV-headless |
| Local models | ONNX Runtime; RapidOCR-class OCR; fastembed-class small multilingual embedder (baked into the image) |
| Matching | rapidfuzz, unidecode plus a German umlaut map, ISO 20275 legal-form table |
| Crypto / tokens | stdlib hmac/hashlib, itsdangerous |
| Runtime PDFs | ReportLab (decision memo) |
| Dev-only tooling | Faker (en_IN, en_US, de_DE), python-stdnum (validator oracle), pypdf (fill official forms), Jinja2 + a PDF renderer for synthetic certificates, an augmentation library for scan degradation, Hypothesis, pytest, pytest-asyncio, ruff, mypy |
| Frontend | React 18, Vite, TypeScript, Tailwind, shadcn/ui, TanStack Query, Zustand, React Router, react-pdf, Cytoscape.js, framer-motion |
| Packaging | Multi-stage Dockerfile (Node build, Python runtime serving API + UI); docker compose (dev, prod) |
| Edge / TLS | Caddy |
| CI/CD | GitHub Actions, GitHub Container Registry |
| Secrets | `.env` on the VM (mode 600) and GitHub Actions secrets |
| Observability | Structured JSON logs, in-app ledger, `/api/health`, free uptime monitor |

Changes from the earlier plan: managed Postgres, bucket, secret manager and the credit-backed cloud model endpoint are removed (they were tied to the cloud account we cannot use). The model gateway keeps its design; it simply has API-key providers only.

---

## 3. Datasets to look for

Constraints that apply to all: record **source, date and license note** per file; prefer official or open sources; snapshots must be **dated**; keep raw bulk files out of git; use only blank forms, public specimens or fictional data (no real person's documents).

| # | Dataset | Used for | Format / size notes | Constraints and traps |
|---|---|---|---|---|
| 1 | **IFSC branch dataset** (open, community-maintained) | R-IN-008, MICR check, bank name | JSON/CSV, tens of MB | Check whether MICR is included and for what share of branches. Dated snapshot. |
| 2 | **Sanctions lists**: OFAC SDN, EU consolidated, UN consolidated (UK optional) | R-INT-001/002, hostile name pairs | XML/CSV | Official downloads. Need alias fields. Keep file hash and date. Fuzzy hits go to humans. |
| 3 | **GLEIF LEI data** (legal names, other names, legal form) | Name pairs, optional enrichment | Very large; filter to IN/US/DE | Do not commit raw. Filter to a few thousand rows. |
| 4 | **ISO 20275 entity legal forms** (published through GLEIF) | Legal-suffix canonicalization (Pvt Ltd, GmbH, LLC...) | Small CSV | Core to name matching. Add your own variants (Pvt., Private). |
| 5 | **SEC EDGAR company data** (names, former names) | US name pairs, realistic US vendors | JSON | Requires a descriptive User-Agent header and polite rate. |
| 6 | **Official blank forms**: IRS W-9, W-8BEN, W-8BEN-E | Real-layout tests, EC6 wrong-form trap | PDF | Fill with fictional data using a PDF form library. |
| 7 | **Layout specimens**: GST registration certificate, PAN card, Certificate of Incorporation, cancelled cheque, bank letters, Udyam, German VAT confirmation, Handelsregister extract, German bank confirmation | Held-out and real-format test sets | PDF/PNG/JPG | Provenance often unclear: record it. Recreate with fictional data. Never use real people's documents. |
| 8 | **GST state codes**, **PAN holder-type table**, **PIN-to-state directory** | R-IN-003/005/007, address checks | Small CSV | PIN directory comes from an open-data portal; verify license and freshness. |
| 9 | **German bank-code directory (Bundesbank)** | IBAN bank code to BIC/bank-name consistency | TXT/CSV | Verify current download format. |
| 10 | **IBAN registry** (length and structure per country) | R-DE-001 | JSON/CSV | Or take from the standards library. Verify against a second source. |
| 11 | **US routing-number directory** (optional) | Institution name lookup | TXT | Checksum alone is enough if unavailable. |
| 12 | **Free-mail and disposable-mail domain lists** | R-INT-009 | TXT | Public community lists; verify upkeep. |
| 13 | **ISO 3166 countries, currencies, phone codes** | Cross-border logic | CSV | Standard. |
| 14 | **Scan stress sets** (optional): public form-understanding and receipt datasets | Scan tier stress | PNG/JPG | Optional. Check each license. |
| 15 | **Indian company names** (optional, from an open-data company master if available) | Realistic fictional vendors, name pairs | CSV | Verify availability and license. |

What you generate yourself (not downloaded): synthetic vendor documents (dev layouts and held-out layouts from a different template author and model family), degraded scans, ~300 labeled name pairs, scenario folders, reply bundles, a seeded vendor master (30 vendors, 3 previously rejected), fictional watchlist entries.

---

## 4. APIs to look for

Requirements, not product names. For every provider, record: free-tier limits, whether a card is needed, whether prompts may be used for training, and measured latency.

### 4.1 Model slots (get 3-5 providers per slot unless noted)

| Slot | Must have | Preference | Hard rejects |
|---|---|---|---|
| **V1 vision extractor** | Image input via base64; JSON-schema or reliable JSON mode; context of 32k+ tokens; reads small printed digits and Indian/US/German forms | Different model families across the pool; at least 10 requests/min | No image input; no structured output; free tier that blocks images |
| **Q1 independent verifier** (2-3) | Same as V1 but a **different family** from your V1 primary | Fast | Same underlying model as V1 |
| **T1 structured reasoner** | JSON mode; 16k+ context; low latency (3 s target); stable at temperature 0 | 2+ families | Reasoning-only models with long hidden thinking (latency) |
| **W1 writer** (2-3) | Follows a constraint list; keeps tone; 8k+ context | Good at short professional email | None special (a template fallback exists) |
| **Model-family separation** | Documents generated by family A, name pairs labeled by family B, runtime judge from family C | Write the assignment in `fixtures/PROVENANCE.md` | One family doing all three |

**General API constraints**
- One adapter shape (OpenAI-compatible chat) covers most providers; list any provider that needs a native adapter.
- Payload limit: be able to send 1-4 MB of images per call.
- Free tiers in 2026 changed often (flagship models moved behind paid tiers; some free tiers require opting into data training or phone verification, per aggregator lists). **Run the Day 1 benchmark and do not trust any list, including this one.**
- Use synthetic data only. Say so when asked about data-use terms.
- Keys live in `.env` / secrets only. Never in the repo or the image.

### 4.2 Non-model APIs

| Need | Requirement | Notes |
|---|---|---|
| **E1 email** | SMTP or HTTP API that can send to your own mailbox with no domain ownership | Optional real send. The in-app inbox is primary. |
| **EU VAT validation** | Free, no key, JSON | Enrichment only, never required; cache results; Germany often returns no name or address. |
| **LEI lookup** | Free, no key | Enrichment only; cache. |
| **SEC EDGAR** | No key, User-Agent required | Dev-time data pulls only. |
| **Domain age (RDAP)** | Public, no key | Optional soft signal, cached, never blocking. |
| **Uptime monitor** | Free HTTP check every few minutes | Keeps the cold standby warm. Verify free limits. |
| **Container registry + CI** | Free for your repo | GitHub Container Registry and Actions. |
| **Tunnel (hot standby)** | Free HTTPS tunnel to localhost | Quick tunnel is enough for a standby. |

Not needed: any paid KYB/registry API, any cloud model endpoint tied to a cloud account, any search API.

---

## 5. Open items I could not verify

1. Exact AWS Free plan instance types and whether a card is required at signup.
2. Oracle Arm capacity in your region.
3. Render free Postgres limits (use SQLite on the cold standby to avoid it).
4. Whether the IFSC dataset carries MICR for enough branches.
5. Current per-provider free limits and data-use terms.
6. Whether specific public specimens are redistributable.
7. Certificate rate limits if using a shared wildcard hostname for HTTPS.
