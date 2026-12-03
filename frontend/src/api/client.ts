export interface RunEvent {
  id: number;
  run_id: string;
  case_id: string;
  seq: number;
  stage: string;
  type: string;
  payload: Record<string, unknown>;
  prev_hash: string;
  hash: string;
  ts: string;
  mode: "LIVE" | "CACHED" | "REPLAY";
  duration_ms: number | null;
}

export interface RunDetail {
  run_id: string;
  case_id: string;
  vendor_name: string;
  status: string;
  case_status: string;
  mode: "LIVE" | "CACHED" | "REPLAY";
  head_hash: string | null;
  events: RunEvent[];
}

export interface LedgerVerification {
  case_id: string;
  verified: boolean;
  event_count: number;
  head_hash: string;
  first_broken_seq: number | null;
  reason: string | null;
}

export interface HealthResponse {
  status: string;
  db_ok: boolean;
  llm_mode: "LIVE" | "CACHED" | "REPLAY";
  reference_data: Record<string, boolean>;
  providers: Record<
    string,
    { family: string; model: string; vision: boolean; key_configured: boolean }
  >;
  cassette_count: number;
  chaos: {
    all_ai_off: boolean;
    vision_off: boolean;
    judge_off: boolean;
    writer_off: boolean;
    registries_off: boolean;
    sanctions_unavailable: boolean;
    disabled_providers: string[];
  };
  sim_clock: { now: string; offset_seconds: number };
}

export interface CaseListItem {
  case_id: string;
  vendor_name: string;
  country: string;
  current_status: string;
  route: string;
  risk_band: string;
  coverage: string;
  sla_due: string | null;
  updated_at: string | null;
}

export interface FindingItem {
  code: string;
  klass: "BLOCK" | "HOLD" | "FIX" | "WARN" | "INFO";
  disclosure: "SPECIFIC" | "GENERIC" | "SILENT";
  reason_plain: string;
  remediation: string | null;
  evidence: Array<{
    source: string;
    doc_id?: string;
    page?: number;
    bbox?: number[];
    snippet?: string;
    confidence?: number;
  }>;
}

export interface CaseDetail {
  case: {
    case_id: string;
    vendor_name: string;
    country: string;
    current_status: string;
    route: string;
    risk_band: string;
    sla_due: string | null;
  };
  decision: {
    status: string;
    internal_status: string;
    route: string;
    risk_band: string;
    coverage: string;
    remediation_set: Array<{
      item_id: string;
      target_doc?: string;
      field?: string;
      instruction: string;
      disclosure: string;
    }>;
    reason_cards: Array<{
      code: string;
      rule_id: string;
      klass: string;
      title: string;
      explanation: string;
      disclosure: string;
      evidence_snippets: string[];
    }>;
    policy_id: string;
    policy_version: string;
    policy_hash: string;
  } | null;
  findings: FindingItem[];
  submissions: Array<{
    submission_id: string;
    version: number;
    payload: Record<string, unknown>;
    submitted_at: string;
  }>;
  communications: Array<{
    comm_id: string;
    template: string;
    vendor_text: string;
    internal_text: string;
    lint_result: {
      passed: boolean;
      leaks_found: string[];
      unmasked_ids: string[];
      violations: string[];
    };
    sent_at: string;
  }>;
  overrides: Array<{
    actor: string;
    role: string;
    action: string;
    reason: string;
    second_approver: string | null;
    ts: string;
  }>;
}

export interface WhatIfKnobs {
  bank_letter_max_age_days?: number;
  name_auto_threshold?: number;
  third_party_payee_class?: string;
  prior_rejection_block_reasons?: string[];
  risk_appetite?: string;
}

export interface WhatIfResponse {
  case_id: string;
  original_decision: {
    status: string;
    route: string;
    risk_band: string;
    coverage: string;
    findings_count: number;
    remediation_set: unknown[];
  };
  whatif_decision: {
    status: string;
    route: string;
    risk_band: string;
    coverage: string;
    findings_count: number;
    remediation_set: unknown[];
  };
  findings_diff: Array<{
    rule_id: string;
    change: string;
    from_class: string;
    to_class: string;
    reason: string;
  }>;
  plain_diff: string;
  locked_rules: Array<{ rule_id: string; reason: string }>;
  applied_knobs: Record<string, unknown>;
}

export interface CompareResponse {
  case_id: string;
  vendor_name: string;
  country: string;
  comparison_verdict: string;
  narrative: string;
  naive: {
    status: string;
    route: string;
    checks: Array<{
      check: string;
      description: string;
      passed: boolean;
      detail: string;
    }>;
    all_passed: boolean;
    passed_count: number;
    total_checks: number;
    name_score: number;
    pipeline: string;
  };
  vendorgate: {
    status: string;
    route: string;
    risk_band: string;
    coverage: string;
    findings_count: number;
    top_findings: Array<{
      code: string;
      klass: string;
      reason_plain: string;
    }>;
  };
}

export interface GraphPayload {
  nodes: Array<{ id: string; label: string; kind?: string }>;
  edges: Array<{ source: string; target: string; reason?: string }>;
  links: Array<Record<string, unknown>>;
}

export interface ScenarioItem {
  id: string;
  title: string;
  country: string;
  attacker_intent: string;
  narrative: string;
  category: string;
  expected_status: string;
  expected_route: string;
  expected_reasons: string[];
}

export interface RulebookItem {
  id: string;
  stage: string;
  jurisdictions: string[];
  plain: string;
  on_fail: string;
  disclosure: string;
  required: boolean;
}

// API functions
export async function startDummyRun(
  vendorName = "Kaveri Precision Tooling Private Limited"
): Promise<{ case_id: string; run_id: string; submission_id: string; mode: string }> {
  const res = await fetch("/api/dev/dummy-run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ vendor_name: vendorName }),
  });
  if (!res.ok) throw new Error(`Failed to start dummy run: ${res.status}`);
  return res.json();
}

export async function fetchRunDetail(runId: string): Promise<RunDetail> {
  const res = await fetch(`/api/runs/${encodeURIComponent(runId)}`);
  if (!res.ok) throw new Error(`Run fetch failed: ${res.status}`);
  return res.json();
}

export async function fetchLatestRun(): Promise<RunDetail | null> {
  const res = await fetch("/api/runs/latest");
  if (!res.ok) return null;
  const data = await res.json();
  if (!data.run) return null;
  return fetchRunDetail(data.run.run_id);
}

export async function verifyCaseLedger(caseId: string): Promise<LedgerVerification> {
  const res = await fetch(`/api/ledger/verify/${encodeURIComponent(caseId)}`);
  if (!res.ok) throw new Error(`Verify failed: ${res.status}`);
  return res.json();
}

export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch("/api/health");
  if (!res.ok) throw new Error(`Health check failed: ${res.status}`);
  return res.json();
}

export async function updateChaos(payload: Record<string, unknown>): Promise<void> {
  const res = await fetch("/api/chaos", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(`Chaos update failed: ${res.status}`);
}

export async function fetchCases(): Promise<{ cases: CaseListItem[] }> {
  const res = await fetch("/api/cases");
  if (!res.ok) throw new Error(`Fetch cases failed: ${res.status}`);
  return res.json();
}

export async function fetchCaseFile(caseId: string): Promise<CaseDetail> {
  const res = await fetch(`/api/cases/${encodeURIComponent(caseId)}`);
  if (!res.ok) throw new Error(`Fetch case file failed: ${res.status}`);
  return res.json();
}

export async function submitOverride(
  caseId: string,
  payload: {
    actor: string;
    role?: "Reviewer" | "Approver";
    action: "approve" | "request_info" | "reject";
    reason: string;
    second_approver?: string | null;
  }
): Promise<void> {
  const res = await fetch(`/api/cases/${encodeURIComponent(caseId)}/override`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Override failed" }));
    throw new Error(err.detail || "Override failed");
  }
}

export async function fetchCaseGraph(caseId: string): Promise<GraphPayload> {
  const res = await fetch(`/api/cases/${encodeURIComponent(caseId)}/graph`);
  if (!res.ok) throw new Error(`Graph fetch failed: ${res.status}`);
  return res.json();
}

export async function fetchCaseEvents(caseId: string): Promise<{ events: RunEvent[] }> {
  const res = await fetch(`/api/cases/${encodeURIComponent(caseId)}/events`);
  if (!res.ok) throw new Error(`Events fetch failed: ${res.status}`);
  return res.json();
}

export async function whatIfCase(caseId: string, knobs: WhatIfKnobs): Promise<WhatIfResponse> {
  const res = await fetch(`/api/cases/${encodeURIComponent(caseId)}/whatif`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(knobs),
  });
  if (!res.ok) throw new Error(`What-if calculation failed: ${res.status}`);
  return res.json();
}

export async function compareCase(caseId: string): Promise<CompareResponse> {
  const res = await fetch(`/api/cases/${encodeURIComponent(caseId)}/compare`);
  if (!res.ok) throw new Error(`Compare failed: ${res.status}`);
  return res.json();
}

export function getCaseMemoUrl(caseId: string): string {
  return `/api/cases/${encodeURIComponent(caseId)}/memo.pdf`;
}

export async function fetchScenarios(): Promise<{ scenarios: ScenarioItem[] }> {
  const res = await fetch("/api/scenarios");
  if (!res.ok) throw new Error(`Scenarios fetch failed: ${res.status}`);
  return res.json();
}

export async function runScenario(scenarioId: string, mode = "REPLAY"): Promise<any> {
  const res = await fetch(`/api/scenarios/${encodeURIComponent(scenarioId)}/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode }),
  });
  if (!res.ok) throw new Error(`Run scenario failed: ${res.status}`);
  return res.json();
}

export async function runAllScenarios(mode = "REPLAY"): Promise<any> {
  const res = await fetch("/api/scenarios/run-all", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode }),
  });
  if (!res.ok) throw new Error(`Run all scenarios failed: ${res.status}`);
  return res.json();
}

export async function fetchRulebook(): Promise<{ rules: RulebookItem[]; count: number }> {
  const res = await fetch("/api/rulebook");
  if (!res.ok) throw new Error(`Rulebook fetch failed: ${res.status}`);
  return res.json();
}

export async function extractLabDocument(file: File): Promise<any> {
  const formData = new FormData();
  formData.append("file", file);
  const res = await fetch("/api/lab/extract", {
    method: "POST",
    body: formData,
  });
  if (!res.ok) throw new Error(`Extraction failed: ${res.status}`);
  return res.json();
}

export async function uploadCustomCase(
  file: File,
  vendorName = "",
  country = "IN",
  slot = "bank_letter",
  file2: File | null = null,
  slot2 = "pan_card"
): Promise<{
  case_id: string;
  run_id: string;
  submission_id: string;
  vendor_name: string;
  status: string;
  route: string;
  risk_band: string;
}> {
  const formData = new FormData();
  formData.append("file", file);
  if (file2) {
    formData.append("file2", file2);
    formData.append("slot2", slot2);
  }
  formData.append("vendor_name", vendorName);
  formData.append("country", country);
  formData.append("slot", slot);

  const res = await fetch("/api/cases/upload", {
    method: "POST",
    body: formData,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Upload failed" }));
    throw new Error(err.detail || "Upload failed");
  }
  return res.json();
}

export async function advanceSimClock(days = 0, hours = 0, minutes = 0): Promise<any> {
  const res = await fetch("/api/clock/advance", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ days, hours, minutes }),
  });
  if (!res.ok) throw new Error(`Clock advance failed: ${res.status}`);
  return res.json();
}
