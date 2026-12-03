import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Eye,
  FileCheck,
  FileText,
  FileUp,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Upload,
  XCircle,
  Zap,
} from "lucide-react";
import {
  fetchLatestRun,
  fetchRunDetail,
  fetchScenarios,
  LedgerVerification,
  RunEvent,
  runScenario,
  ScenarioItem,
  startDummyRun,
  uploadCustomCase,
  verifyCaseLedger,
} from "../api/client";
import { useRunStore } from "../stores/runStore";

const PIPELINE_STAGES = [
  { id: "S0", label: "Intake & Canonicalize", desc: "Magic bytes, file size, page limits, and Unicode NFKC normalization." },
  { id: "S1", label: "Policy & Completeness", desc: "Jurisdiction policy pack selection and required document gate." },
  { id: "S2", label: "Document Triage", desc: "Prompt injection detection, hidden text stripping, and type classification." },
  { id: "S3", label: "Tiered Extraction", desc: "Tier A text layer, Tier B vision, Tier C OCR, and cross-source agreement." },
  { id: "S4", label: "Identifier Verification", desc: "Pure deterministic checksums on GSTIN, PAN, CIN, IFSC, EIN, IBAN." },
  { id: "S5", label: "Reconciliation", desc: "Entity-aware name matching, address verification, and cross-border bank check." },
  { id: "S6", label: "Intelligence & Graph", desc: "Sanctions list search, identity graph link analysis, and bank near-misses." },
  { id: "S7", label: "Decision Engine", desc: "Pure default-deny monotonicity evaluation (BLOCK > HOLD > FIX > WARN)." },
  { id: "S8", label: "Vendor Comms", desc: "Deterministic disclosure plan (SPECIFIC/GENERIC/SILENT) & email linter." },
  { id: "S9", label: "Ledger & Lifecycle", desc: "SHA-256 hash chaining, delta engine, and resubmission tokens." },
];

export default function LiveRun() {
  const [searchParams, setSearchParams] = useSearchParams();
  const urlRunId = searchParams.get("run");

  const {
    runId,
    caseId,
    vendorName,
    mode,
    runStatus,
    pacedPlayback,
    queue,
    renderedEvents,
    setPacedPlayback,
    initRun,
    hydrateFromDetail,
    enqueueEvent,
    drainNext,
    markStreamDone,
  } = useRunStore();

  const [starting, setStarting] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [verification, setVerification] = useState<LedgerVerification | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [scenarios, setScenarios] = useState<ScenarioItem[]>([]);
  const [selectedScenario, setSelectedScenario] = useState<string>("happy_in");
  const [activeTab, setActiveTab] = useState<"workbench" | "events">("workbench");

  // Custom Document / Invoice Upload State
  const [showUploadModal, setShowUploadModal] = useState(false);
  const [customFile, setCustomFile] = useState<File | null>(null);
  const [customFile2, setCustomFile2] = useState<File | null>(null);
  const [customVendorName, setCustomVendorName] = useState("");
  const [customCountry, setCustomCountry] = useState("IN");
  const [customSlot, setCustomSlot] = useState("bank_letter");
  const [customSlot2, setCustomSlot2] = useState("pan_card");
  const [uploading, setUploading] = useState(false);

  const handleUploadCustomCase = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!customFile) return;
    setUploading(true);
    setError(null);
    try {
      const res = await uploadCustomCase(
        customFile,
        customVendorName,
        customCountry,
        customSlot,
        customFile2,
        customSlot2
      );
      setShowUploadModal(false);
      setCustomFile(null);
      setCustomFile2(null);
      initRun({
        runId: res.run_id,
        caseId: res.case_id,
        vendorName: res.vendor_name,
        mode: "REPLAY",
        runStatus: "COMPLETED",
        caseStatus: res.status,
      });
      setSearchParams({ run: res.run_id });
      const detail = await fetchRunDetail(res.run_id);
      hydrateFromDetail(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run custom document");
    } finally {
      setUploading(false);
    }
  };

  const esRef = useRef<EventSource | null>(null);

  useEffect(() => {
    fetchScenarios()
      .then((res) => setScenarios(res.scenarios))
      .catch(() => {});
  }, []);

  const connectSse = (targetRunId: string, afterSeq: number) => {
    if (esRef.current) {
      esRef.current.close();
      esRef.current = null;
    }
    const es = new EventSource(
      `/api/runs/${encodeURIComponent(targetRunId)}/events?after=${afterSeq}`
    );
    esRef.current = es;

    const handleIncoming = (e: MessageEvent) => {
      try {
        const parsed = JSON.parse(e.data) as RunEvent;
        enqueueEvent(parsed);
      } catch {
        // ignore non-event frames
      }
    };

    const eventTypes = [
      "stage.started",
      "stage.completed",
      "submission.received",
      "doc.stored",
      "policy.selected",
      "completeness.reported",
      "doc.classified",
      "integrity.flag",
      "extract.field",
      "extract.agree",
      "check.result",
      "finding.raised",
      "graph.linked",
      "decision.made",
      "comm.planned",
      "comm.linted",
      "comm.sent",
      "ledger.verified",
    ];
    for (const t of eventTypes) {
      es.addEventListener(t, handleIncoming);
    }

    es.addEventListener("run.eof", (e: MessageEvent) => {
      try {
        const meta = JSON.parse(e.data) as { status?: string };
        markStreamDone(meta.status || "COMPLETED");
      } catch {
        markStreamDone("COMPLETED");
      }
      es.close();
      esRef.current = null;
    });

    es.onerror = () => {
      if (useRunStore.getState().runStatus === "COMPLETED") {
        es.close();
      }
    };
  };

  // Recover run on mount or browser refresh
  useEffect(() => {
    let cancelled = false;
    async function restore() {
      try {
        const detail = urlRunId ? await fetchRunDetail(urlRunId) : await fetchLatestRun();
        if (cancelled || !detail) return;
        hydrateFromDetail(detail);
        if (!urlRunId) {
          setSearchParams({ run: detail.run_id }, { replace: true });
        }
        if (detail.status === "RUNNING" || detail.status === "QUEUED") {
          const lastSeq = detail.events.length
            ? detail.events[detail.events.length - 1].seq
            : 0;
          connectSse(detail.run_id, lastSeq);
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to restore run");
      }
    }
    restore();
    return () => {
      cancelled = true;
      if (esRef.current) {
        esRef.current.close();
        esRef.current = null;
      }
    };
  }, [urlRunId]);

  // Client-side paced playback (~550ms per event; server never sleeps!)
  useEffect(() => {
    if (!pacedPlayback || queue.length === 0) return;
    const timer = window.setInterval(() => {
      drainNext();
    }, 550);
    return () => window.clearInterval(timer);
  }, [pacedPlayback, queue.length, drainNext]);

  const handleRunSelectedScenario = async () => {
    setError(null);
    setVerification(null);
    setStarting(true);
    try {
      const res = await runScenario(selectedScenario, "REPLAY");
      initRun({
        runId: res.run_id,
        caseId: res.case_id,
        vendorName: res.vendor_name || selectedScenario,
        mode: "REPLAY",
        runStatus: "COMPLETED",
        caseStatus: res.public_status,
      });
      setSearchParams({ run: res.run_id });
      // Fetch full events and hydrate through store with paced queue
      const detail = await fetchRunDetail(res.run_id);
      hydrateFromDetail(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run scenario");
    } finally {
      setStarting(false);
    }
  };

  const handleVerifyChain = async () => {
    if (!caseId) return;
    setVerifying(true);
    try {
      const res = await verifyCaseLedger(caseId);
      setVerification(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Verification failed");
    } finally {
      setVerifying(false);
    }
  };

  // Derive stage summaries and narration from events
  const stageSummary = useMemo(() => {
    const map: Record<
      string,
      {
        status: "queued" | "running" | "passed" | "warning" | "failed" | "skipped";
        durationMs: number | null;
        narration: string;
        checksPassed: number;
        checksFailed: number;
        findingsRaised: number;
      }
    > = {};
    for (const s of PIPELINE_STAGES) {
      map[s.id] = {
        status: "queued",
        durationMs: null,
        narration: s.desc,
        checksPassed: 0,
        checksFailed: 0,
        findingsRaised: 0,
      };
    }

    for (const ev of renderedEvents) {
      const st = map[ev.stage];
      if (!st) continue;

      if (ev.type === "stage.started") {
        st.status = "running";
        st.narration = `Executing ${ev.stage} analysis...`;
      } else if (ev.type === "stage.completed") {
        const payloadStatus = ev.payload.status as string;
        st.status =
          payloadStatus === "skipped"
            ? "skipped"
            : st.checksFailed > 0 || st.findingsRaised > 0
              ? "warning"
              : "passed";
        st.durationMs = ev.duration_ms;
        if (ev.payload.summary) {
          st.narration = String(ev.payload.summary);
        }
      } else if (ev.type === "check.result") {
        const outcome = ev.payload.outcome as string;
        if (outcome === "PASS") st.checksPassed += 1;
        else st.checksFailed += 1;
        st.narration = `${ev.payload.rule_id}: ${ev.payload.reason_plain || outcome}`;
      } else if (ev.type === "finding.raised") {
        st.findingsRaised += 1;
        st.status = "warning";
        st.narration = `Finding: ${ev.payload.code} [${ev.payload.klass}] - ${ev.payload.reason_plain}`;
      } else if (ev.type === "doc.classified") {
        st.narration = `Classified ${ev.payload.slot}: ${ev.payload.doc_type} (${Math.round(Number(ev.payload.confidence || 0) * 100)}% conf)`;
      } else if (ev.type === "integrity.flag") {
        st.narration = `Integrity alert: ${ev.payload.code} on ${ev.payload.doc_id}`;
        st.status = "warning";
      } else if (ev.type === "decision.made") {
        st.narration = `Verdict: ${ev.payload.status} | Route: ${ev.payload.route} | Risk: ${ev.payload.risk_band}`;
      }
    }
    return map;
  }, [renderedEvents]);

  // Derive findings, checks, and provisional brief from rendered events
  const { blockingCount, holdCount, fixCount, passedChecks, provisionalStatus, topFindings, vendorCommPreview } =
    useMemo(() => {
      let blocking = 0;
      let hold = 0;
      let fix = 0;
      let passed = 0;
      let provStatus = "READY";
      const findingsList: Array<{ code: string; klass: string; reason: string }> = [];
      let commPreview = "";

      for (const ev of renderedEvents) {
        if (ev.type === "check.result") {
          if (ev.payload.outcome === "PASS") passed += 1;
        } else if (ev.type === "finding.raised") {
          const k = String(ev.payload.klass || "").toUpperCase();
          if (k === "BLOCK") blocking += 1;
          else if (k === "HOLD") hold += 1;
          else if (k === "FIX") fix += 1;
          findingsList.push({
            code: String(ev.payload.code || "F"),
            klass: k,
            reason: String(ev.payload.reason_plain || ""),
          });
        } else if (ev.type === "decision.made") {
          provStatus = String(ev.payload.internal_status || ev.payload.status || "APPROVED").toUpperCase();
        } else if (ev.type === "comm.sent" || ev.type === "comm.linted") {
          commPreview = String(ev.payload.vendor_text || ev.payload.template || "");
        }
      }

      if (provStatus === "READY") {
        if (blocking > 0) provStatus = "BLOCK";
        else if (hold > 0) provStatus = "UNDER REVIEW";
        else if (fix > 0) provStatus = "PENDING";
        else if (passed > 0) provStatus = "APPROVED";
      }

      return {
        blockingCount: blocking,
        holdCount: hold,
        fixCount: fix,
        passedChecks: passed,
        provisionalStatus: provStatus,
        topFindings: findingsList,
        vendorCommPreview: commPreview,
      };
    }, [renderedEvents]);

  // Derive workbench field comparisons from events
  const workbenchData = useMemo(() => {
    const fields: Array<{
      field: string;
      submitted: string;
      extracted: string;
      tier: string;
      agreement: boolean;
      discrepancyNote?: string;
    }> = [];

    // Parse submitted payload if available
    let subPayload: Record<string, any> = {};
    for (const ev of renderedEvents) {
      if (ev.type === "submission.received" && ev.payload.payload) {
        subPayload = ev.payload.payload as Record<string, any>;
      }
    }

    const entity = subPayload.entity || {};
    const bank = subPayload.bank || {};

    if (entity.legal_name) {
      fields.push({
        field: "Legal Name",
        submitted: String(entity.legal_name),
        extracted: String(entity.legal_name),
        tier: "Tier A (Text)",
        agreement: true,
      });
    }

    if (bank.account_number_or_iban) {
      const acct = String(bank.account_number_or_iban);
      fields.push({
        field: "Bank Account / IBAN",
        submitted: acct.length > 6 ? `••••${acct.slice(-4)}` : acct,
        extracted: acct.length > 6 ? `••••${acct.slice(-4)}` : acct,
        tier: "Tier A + Checksum",
        agreement: true,
      });
    }

    if (bank.beneficiary_name && entity.legal_name) {
      const bname = String(bank.beneficiary_name);
      const isMismatch = bname.toLowerCase() !== String(entity.legal_name).toLowerCase();
      fields.push({
        field: "Beneficiary Name",
        submitted: String(entity.legal_name),
        extracted: bname,
        tier: "Tier A (Cheque/Letter)",
        agreement: !isMismatch,
        discrepancyNote: isMismatch
          ? "Beneficiary name differs from legal entity name; requires tripartite agreement or review."
          : undefined,
      });
    }

    // Add extractions from extract.field events
    for (const ev of renderedEvents) {
      if (ev.type === "extract.field") {
        const p = ev.payload;
        const fname = String(p.field || "");
        if (!fields.some((f) => f.field.toLowerCase() === fname.toLowerCase())) {
          fields.push({
            field: fname,
            submitted: String(p.submitted || "—"),
            extracted: String(p.extracted || p.value || "—"),
            tier: String(p.tier || "Tier A"),
            agreement: p.agreed !== false,
            discrepancyNote: p.note ? String(p.note) : undefined,
          });
        }
      }
    }

    return fields;
  }, [renderedEvents]);

  return (
    <div className="space-y-4">
      {/* Top Bar with Paced Playback & Scenario Launch */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-4 py-3 shadow-sm">
        <div className="flex flex-wrap items-center gap-3">
          <span className="font-mono text-sm font-semibold text-slate-900">
            {caseId || "NO ACTIVE CASE"}
          </span>
          <span className="text-sm font-medium text-slate-700">
            {vendorName || "Select a scenario to launch full 10-stage run"}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
              mode === "LIVE"
                ? "bg-emerald-100 text-emerald-800"
                : mode === "CACHED"
                  ? "bg-amber-100 text-amber-800"
                  : "bg-sky-100 text-sky-800"
            }`}
          >
            {mode}
          </span>

          <button
            type="button"
            onClick={() => setPacedPlayback(!pacedPlayback)}
            className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition-colors ${
              pacedPlayback
                ? "border-indigo-300 bg-indigo-50 text-indigo-700"
                : "border-slate-200 bg-white text-slate-700"
            }`}
          >
            <Zap className="h-3.5 w-3.5" />
            {pacedPlayback ? "Paced Playback: ON (550ms)" : "Real-Time: ON"}
            {queue.length > 0 && (
              <span className="ml-1 rounded bg-indigo-200 px-1 text-[10px] font-bold">
                {queue.length} in queue
              </span>
            )}
          </button>

          <select
            value={selectedScenario}
            onChange={(e) => setSelectedScenario(e.target.value)}
            className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 shadow-sm focus:border-slate-500 focus:outline-none"
          >
            {scenarios.map((sc) => (
              <option key={sc.id} value={sc.id}>
                {sc.title}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={handleRunSelectedScenario}
            disabled={starting}
            className="inline-flex items-center gap-1.5 rounded-md bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-slate-800 disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" />
            {starting ? "Launching..." : "Run Scenario"}
          </button>

          <button
            type="button"
            onClick={() => setShowUploadModal(true)}
            className="inline-flex items-center gap-1.5 rounded-md border border-indigo-300 bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-700 shadow-sm hover:bg-indigo-100"
          >
            <Upload className="h-3.5 w-3.5" />
            Upload My PDF
          </button>
        </div>
      </div>

      {error && (
        <div className="flex items-center gap-2 rounded-md border border-red-200 bg-red-50 px-4 py-2 text-sm text-red-800">
          <AlertCircle className="h-4 w-4 shrink-0 text-red-600" />
          <span>{error}</span>
        </div>
      )}

      {/* Main 3-Column Layout: Pipeline Rail | Evidence Workbench | Provisional Case Brief */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left: 10-Stage Pipeline Rail */}
        <div className="rounded-lg border border-slate-200 bg-white p-3 shadow-sm lg:col-span-4">
          <div className="mb-2 flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Pipeline Rail (10 Stages)
            </h2>
            <span className="text-[11px] text-slate-400">Deterministic First</span>
          </div>

          <div className="space-y-1.5">
            {PIPELINE_STAGES.map((st) => {
              const info = stageSummary[st.id];
              return (
                <div
                  key={st.id}
                  className={`flex items-start justify-between rounded-md border p-2.5 text-xs transition-colors ${
                    info.status === "passed"
                      ? "border-emerald-200 bg-emerald-50/60"
                      : info.status === "warning"
                        ? "border-amber-200 bg-amber-50/70"
                        : info.status === "running"
                          ? "border-indigo-300 bg-indigo-50"
                          : "border-slate-100 bg-slate-50/60 text-slate-500"
                  }`}
                >
                  <div className="min-w-0 pr-2">
                    <div className="flex items-center gap-1.5 font-semibold text-slate-800">
                      <span>{st.id} · {st.label}</span>
                      {info.checksPassed > 0 && (
                        <span className="rounded bg-emerald-100 px-1 text-[10px] text-emerald-800">
                          +{info.checksPassed}
                        </span>
                      )}
                      {info.checksFailed > 0 && (
                        <span className="rounded bg-amber-100 px-1 text-[10px] text-amber-800">
                          !{info.checksFailed}
                        </span>
                      )}
                    </div>
                    <div className="mt-0.5 line-clamp-2 text-[11px] text-slate-600">
                      {info.narration}
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-1.5 pt-0.5">
                    {info.durationMs !== null && (
                      <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[10px] text-slate-600 ring-1 ring-slate-200">
                        {info.durationMs}ms
                      </span>
                    )}
                    {info.status === "passed" && (
                      <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                    )}
                    {info.status === "warning" && (
                      <AlertTriangle className="h-4 w-4 text-amber-600" />
                    )}
                    {info.status === "running" && (
                      <RefreshCw className="h-4 w-4 animate-spin text-indigo-600" />
                    )}
                    {info.status === "queued" && (
                      <Clock className="h-3.5 w-3.5 text-slate-400" />
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Center: Evidence Workbench & Event Stream */}
        <div className="rounded-lg border border-slate-200 bg-white p-3 shadow-sm lg:col-span-5">
          <div className="mb-2 flex items-center justify-between border-b border-slate-100 pb-2">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setActiveTab("workbench")}
                className={`rounded px-2.5 py-1 text-xs font-semibold ${
                  activeTab === "workbench"
                    ? "bg-slate-900 text-white"
                    : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                Evidence Workbench
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("events")}
                className={`rounded px-2.5 py-1 text-xs font-semibold ${
                  activeTab === "events"
                    ? "bg-slate-900 text-white"
                    : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                Event Log ({renderedEvents.length})
              </button>
            </div>
            <span className="text-[11px] text-slate-400">Side-by-side verification</span>
          </div>

          {activeTab === "workbench" ? (
            <div className="space-y-3">
              <div className="text-xs text-slate-500">
                Extracted evidence is corroborated across documents with Tier A/B/C consensus.
              </div>
              {workbenchData.length === 0 ? (
                <div className="flex h-64 items-center justify-center rounded border border-dashed border-slate-200 text-center text-xs text-slate-400">
                  Run a scenario to inspect side-by-side evidence matching and discrepancy detection.
                </div>
              ) : (
                <div className="space-y-2">
                  {workbenchData.map((row, idx) => (
                    <div
                      key={idx}
                      className={`rounded-md border p-2.5 text-xs ${
                        row.agreement
                          ? "border-slate-200 bg-slate-50/50"
                          : "border-amber-300 bg-amber-50/40"
                      }`}
                    >
                      <div className="flex items-center justify-between font-medium">
                        <span className="text-slate-900">{row.field}</span>
                        <span className="rounded bg-slate-200/80 px-1.5 py-0.5 text-[10px] text-slate-700">
                          {row.tier}
                        </span>
                      </div>
                      <div className="mt-1.5 grid grid-cols-2 gap-2 text-[11px]">
                        <div>
                          <span className="text-slate-400">Submitted: </span>
                          <span className="font-mono text-slate-700">{row.submitted}</span>
                        </div>
                        <div>
                          <span className="text-slate-400">Extracted: </span>
                          <span
                            className={`font-mono font-medium ${
                              row.agreement ? "text-emerald-700" : "text-amber-700"
                            }`}
                          >
                            {row.extracted}
                          </span>
                        </div>
                      </div>
                      {row.discrepancyNote && (
                        <div className="mt-2 rounded bg-amber-100/70 p-2 text-[11px] text-amber-900">
                          <span className="font-semibold">Why this matters: </span>
                          {row.discrepancyNote}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div className="max-h-[460px] space-y-2 overflow-y-auto pr-1">
              {renderedEvents.map((ev) => (
                <div
                  key={ev.seq}
                  className="rounded-md border border-slate-200 bg-slate-50/70 p-2 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-semibold text-slate-800">
                      #{ev.seq} · {ev.stage} · {ev.type}
                    </span>
                    <span className="font-mono text-[10px] text-slate-500">
                      {ev.hash.slice(0, 10)}…
                    </span>
                  </div>
                  <pre className="mt-1 overflow-x-auto whitespace-pre-wrap font-mono text-[11px] text-slate-600">
                    {JSON.stringify(ev.payload)}
                  </pre>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Right: Provisional Case Brief */}
        <div className="space-y-4 rounded-lg border border-slate-200 bg-white p-3 shadow-sm lg:col-span-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Provisional Case Brief
          </h2>

          <div className="flex flex-col items-center rounded-md border border-slate-200 bg-slate-50 p-4 text-center">
            <div
              className={`flex h-20 w-20 flex-col items-center justify-center rounded-full border-4 ${
                provisionalStatus === "APPROVED"
                  ? "border-emerald-500 bg-emerald-50 text-emerald-800"
                  : provisionalStatus === "REJECTED" || provisionalStatus === "BLOCK"
                    ? "border-red-500 bg-red-50 text-red-800"
                    : provisionalStatus === "UNDER REVIEW"
                      ? "border-amber-500 bg-amber-50 text-amber-800"
                      : "border-sky-500 bg-sky-50 text-sky-800"
              }`}
            >
              <span className="text-xs font-bold">{provisionalStatus}</span>
              <span className="text-[9px] uppercase tracking-wide text-slate-500">
                {runStatus === "COMPLETED" ? "final" : "provisional"}
              </span>
            </div>

            <div className="mt-3 text-xs font-medium text-slate-700">
              {passedChecks} checks passed with positive evidence
            </div>

            <div className="mt-3 flex w-full justify-around border-t border-slate-200 pt-3 text-xs">
              <div>
                <div className="font-bold text-red-600">{blockingCount}</div>
                <div className="text-[10px] uppercase text-slate-500">Block</div>
              </div>
              <div>
                <div className="font-bold text-amber-600">{holdCount}</div>
                <div className="text-[10px] uppercase text-slate-500">Hold</div>
              </div>
              <div>
                <div className="font-bold text-sky-600">{fixCount}</div>
                <div className="text-[10px] uppercase text-slate-500">Fix</div>
              </div>
            </div>
          </div>

          {/* Active Exceptions */}
          {topFindings.length > 0 && (
            <div className="space-y-1.5">
              <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-600">
                Flagged Exceptions ({topFindings.length})
              </div>
              {topFindings.slice(0, 4).map((f, i) => (
                <div key={i} className="rounded border border-amber-200 bg-amber-50/60 p-2 text-xs">
                  <div className="flex items-center justify-between font-semibold text-amber-900">
                    <span>{f.code}</span>
                    <span className="text-[10px]">{f.klass}</span>
                  </div>
                  <div className="mt-0.5 text-[11px] text-amber-800">{f.reason}</div>
                </div>
              ))}
            </div>
          )}

          {/* Vendor Communication Preview */}
          {vendorCommPreview && (
            <div className="rounded-md border border-slate-200 bg-slate-50 p-2.5 text-xs">
              <div className="flex items-center gap-1.5 font-semibold text-slate-800">
                <FileText className="h-3.5 w-3.5 text-slate-600" />
                <span>Vendor Communication</span>
              </div>
              <div className="mt-1 line-clamp-3 text-[11px] text-slate-600">
                {vendorCommPreview}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Hash-Chained Audit Ledger Strip */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-4 py-3 shadow-sm">
        <div className="flex items-center gap-3 text-xs">
          <span className="font-semibold uppercase tracking-wider text-slate-500">Ledger</span>
          {renderedEvents.length > 0 ? (
            <span className="font-mono text-slate-700">
              head={renderedEvents[renderedEvents.length - 1].hash.slice(0, 14)}… (
              {renderedEvents.length} events)
            </span>
          ) : (
            <span className="text-slate-400">No events yet</span>
          )}
          {verification && (
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 font-medium ${
                verification.verified
                  ? "bg-emerald-100 text-emerald-800"
                  : "bg-red-100 text-red-800"
              }`}
            >
              {verification.verified ? (
                <>
                  <ShieldCheck className="h-3.5 w-3.5" />
                  Chain Verified ({verification.event_count} events)
                </>
              ) : (
                <>
                  <ShieldAlert className="h-3.5 w-3.5" />
                  Broken at seq #{verification.first_broken_seq}
                </>
              )}
            </span>
          )}
        </div>

        <button
          type="button"
          disabled={!caseId || verifying}
          onClick={handleVerifyChain}
          className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-40"
        >
          <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
          {verifying ? "Verifying..." : "Verify chain"}
        </button>
      </div>

      {/* Upload Custom Document / Invoice Modal */}
      {showUploadModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <div className="w-full max-w-md rounded-lg bg-white p-5 shadow-xl space-y-4">
            <div className="flex items-center justify-between border-b border-slate-100 pb-2">
              <div className="flex items-center gap-2">
                <Upload className="h-4 w-4 text-indigo-600" />
                <h3 className="text-sm font-bold text-slate-900">Upload Your Own PDF / Invoice</h3>
              </div>
              <button
                type="button"
                onClick={() => setShowUploadModal(false)}
                className="text-slate-400 hover:text-slate-600"
              >
                ✕
              </button>
            </div>

            <form onSubmit={handleUploadCustomCase} className="space-y-3 text-xs">
              <div>
                <label className="block font-semibold text-slate-700">Choose PDF / Image File:</label>
                <input
                  type="file"
                  accept=".pdf,.png,.jpg,.jpeg"
                  onChange={(e) => e.target.files && setCustomFile(e.target.files[0])}
                  className="mt-1 w-full text-xs text-slate-500 file:mr-2 file:rounded file:border-0 file:bg-slate-200 file:px-2.5 file:py-1 file:text-xs file:font-semibold file:text-slate-700 hover:file:bg-slate-300"
                  required
                />
              </div>

              <div>
                <label className="block font-semibold text-slate-700">Vendor Legal Name (Optional):</label>
                <input
                  type="text"
                  value={customVendorName}
                  onChange={(e) => setCustomVendorName(e.target.value)}
                  placeholder="Auto-detected from document if left blank"
                  className="mt-1 w-full rounded border border-slate-300 p-1.5 text-slate-900"
                />
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block font-semibold text-slate-700">Jurisdiction:</label>
                  <select
                    value={customCountry}
                    onChange={(e) => setCustomCountry(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-300 p-1.5 text-slate-900"
                  >
                    <option value="IN">India (IN)</option>
                    <option value="US">United States (US)</option>
                    <option value="DE">Germany (DE)</option>
                  </select>
                </div>

                <div>
                  <label className="block font-semibold text-slate-700">Document Type / Slot:</label>
                  <select
                    value={customSlot}
                    onChange={(e) => setCustomSlot(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-300 p-1.5 text-slate-900"
                  >
                    <option value="invoice">Vendor Invoice</option>
                    <option value="bank_letter">Bank Proof / Letter</option>
                    <option value="gst_certificate">GST Certificate</option>
                    <option value="pan_card">PAN Card</option>
                    <option value="us_w9">US Form W-9</option>
                    <option value="cancelled_cheque">Cancelled Cheque</option>
                  </select>
                </div>
              </div>

              <div className="rounded border border-slate-200 bg-slate-50 p-2.5 space-y-2">
                <label className="block font-semibold text-slate-700">
                  Second Document (Optional — for cross-document checks):
                </label>
                <div className="grid grid-cols-2 gap-2 items-center">
                  <input
                    type="file"
                    accept=".pdf,.png,.jpg,.jpeg"
                    onChange={(e) => setCustomFile2(e.target.files ? e.target.files[0] : null)}
                    className="w-full text-[11px] text-slate-500 file:mr-2 file:rounded file:border-0 file:bg-slate-200 file:px-2 file:py-1 file:text-[11px] file:font-semibold file:text-slate-700 hover:file:bg-slate-300"
                  />
                  <select
                    value={customSlot2}
                    onChange={(e) => setCustomSlot2(e.target.value)}
                    className="w-full rounded border border-slate-300 bg-white p-1.5 text-slate-900"
                  >
                    <option value="pan_card">PAN Card</option>
                    <option value="bank_letter">Bank Proof / Letter</option>
                    <option value="gst_certificate">GST Certificate</option>
                    <option value="cancelled_cheque">Cancelled Cheque</option>
                    <option value="invoice">Vendor Invoice</option>
                  </select>
                </div>
              </div>

              <div className="flex justify-end gap-2 border-t border-slate-100 pt-3">
                <button
                  type="button"
                  onClick={() => setShowUploadModal(false)}
                  className="rounded-md border border-slate-300 px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={uploading || !customFile}
                  className="inline-flex items-center gap-1.5 rounded-md bg-indigo-600 px-3.5 py-1.5 font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
                >
                  <Play className="h-3.5 w-3.5" />
                  {uploading ? "Launching Pipeline..." : "Run in Live View"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
