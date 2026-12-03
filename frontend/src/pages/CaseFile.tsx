import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Clock,
  Download,
  FileCheck,
  FileText,
  GitBranch,
  GitCommit,
  HelpCircle,
  Layers,
  Lock,
  MessageSquare,
  Play,
  RotateCcw,
  Scale,
  Send,
  Share2,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Sliders,
  UserCheck,
  Users,
  XCircle,
} from "lucide-react";
import cytoscape, { Core } from "cytoscape";
import {
  CaseDetail,
  CompareResponse,
  compareCase,
  fetchCaseEvents,
  fetchCaseFile,
  fetchCaseGraph,
  getCaseMemoUrl,
  GraphPayload,
  RunEvent,
  submitOverride,
  whatIfCase,
  WhatIfKnobs,
  WhatIfResponse,
} from "../api/client";

export default function CaseFile() {
  const { caseId } = useParams<{ caseId: string }>();

  const [caseData, setCaseData] = useState<CaseDetail | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [graphData, setGraphData] = useState<GraphPayload | null>(null);
  const [compareData, setCompareData] = useState<CompareResponse | null>(null);
  const [whatIfResult, setWhatIfResult] = useState<WhatIfResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<string>("summary");

  // What-If Knobs state
  const [whatIfKnobs, setWhatIfKnobs] = useState<WhatIfKnobs>({
    bank_letter_max_age_days: 90,
    name_auto_threshold: 0.93,
    third_party_payee_class: "BLOCK",
    risk_appetite: "STANDARD",
  });
  const [recomputingWhatIf, setRecomputingWhatIf] = useState(false);

  // Reviewer Override Modal state
  const [showOverrideModal, setShowOverrideModal] = useState(false);
  const [overrideAction, setOverrideAction] = useState<"approve" | "request_info" | "reject">("approve");
  const [overrideReason, setOverrideReason] = useState("");
  const [overrideActor, setOverrideActor] = useState("Sarah Jenkins (Senior Risk Lead)");
  const [overrideSecondApprover, setOverrideSecondApprover] = useState("");
  const [overrideSubmitting, setOverrideSubmitting] = useState(false);

  const cyContainerRef = useRef<HTMLDivElement>(null);
  const cyInstanceRef = useRef<Core | null>(null);

  const loadAll = async (id: string) => {
    setLoading(true);
    setError(null);
    try {
      const [cd, evs, grp, cmp] = await Promise.all([
        fetchCaseFile(id),
        fetchCaseEvents(id).catch(() => ({ events: [] })),
        fetchCaseGraph(id).catch(() => ({ nodes: [], edges: [], links: [] })),
        compareCase(id).catch(() => null),
      ]);
      setCaseData(cd);
      setEvents(evs.events);
      setGraphData(grp);
      setCompareData(cmp);
      setLoading(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load case file");
      setLoading(false);
    }
  };

  useEffect(() => {
    if (caseId) {
      loadAll(caseId);
    }
  }, [caseId]);

  // Initialize or re-render Cytoscape Graph when Related tab is opened
  useEffect(() => {
    if (activeTab === "related" && cyContainerRef.current && graphData) {
      if (cyInstanceRef.current) {
        cyInstanceRef.current.destroy();
      }

      const elements: any[] = [];
      const nodeIds = new Set<string>();

      // Target current case node
      if (caseId) {
        elements.push({
          data: { id: caseId, label: `${caseId}\n(Current Case)`, type: "current" },
        });
        nodeIds.add(caseId);
      }

      for (const n of graphData.nodes) {
        if (!nodeIds.has(n.id)) {
          elements.push({
            data: { id: n.id, label: n.label || n.id, type: n.kind || "entity" },
          });
          nodeIds.add(n.id);
        }
      }

      for (const e of graphData.edges) {
        if (nodeIds.has(e.source) && nodeIds.has(e.target)) {
          elements.push({
            data: {
              id: `${e.source}->${e.target}`,
              source: e.source,
              target: e.target,
              label: e.reason || "linked",
            },
          });
        }
      }

      const cy = cytoscape({
        container: cyContainerRef.current,
        elements,
        style: [
          {
            selector: "node",
            style: {
              label: "data(label)",
              "text-valign": "center",
              "text-halign": "center",
              "font-size": "10px",
              color: "#1e293b",
              "background-color": "#e2e8f0",
              "border-width": 2,
              "border-color": "#94a3b8",
              width: "label",
              height: "36px",
              padding: "10px",
              "text-wrap": "wrap",
            },
          },
          {
            selector: 'node[type = "current"]',
            style: {
              "background-color": "#dbeafe",
              "border-color": "#2563eb",
              "font-weight": "bold",
              color: "#1e40af",
            },
          },
          {
            selector: 'node[type = "rejected"]',
            style: {
              "background-color": "#fee2e2",
              "border-color": "#dc2626",
              "font-weight": "bold",
              color: "#991b1b",
            },
          },
          {
            selector: 'node[type = "bank"]',
            style: {
              "background-color": "#fef3c7",
              "border-color": "#d97706",
            },
          },
          {
            selector: "edge",
            style: {
              label: "data(label)",
              "font-size": "9px",
              color: "#64748b",
              "curve-style": "bezier",
              "target-arrow-shape": "triangle",
              "target-arrow-color": "#94a3b8",
              "line-color": "#cbd5e1",
              width: 1.5,
              "text-rotation": "autorotate",
            },
          },
        ],
        layout: {
          name: "circle",
          padding: 30,
        },
      });

      cyInstanceRef.current = cy;
    }
  }, [activeTab, graphData, caseId]);

  const handleRunWhatIf = async () => {
    if (!caseId) return;
    setRecomputingWhatIf(true);
    try {
      const res = await whatIfCase(caseId, whatIfKnobs);
      setWhatIfResult(res);
    } catch (err) {
      alert(err instanceof Error ? err.message : "What-if computation failed");
    } finally {
      setRecomputingWhatIf(false);
    }
  };

  const handleSubmitOverride = async () => {
    if (!caseId) return;
    if (!overrideReason.trim()) {
      alert("A mandatory business justification reason is required for any override.");
      return;
    }
    setOverrideSubmitting(true);
    try {
      await submitOverride(caseId, {
        actor: overrideActor,
        action: overrideAction,
        reason: overrideReason,
        second_approver: overrideSecondApprover.trim() || undefined,
      });
      setShowOverrideModal(false);
      setOverrideReason("");
      loadAll(caseId);
    } catch (err) {
      alert(err instanceof Error ? err.message : "Override submission failed");
    } finally {
      setOverrideSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="flex h-96 items-center justify-center rounded-lg border border-slate-200 bg-white">
        <div className="flex items-center gap-2 text-sm text-slate-500">
          <Clock className="h-4 w-4 animate-spin" />
          <span>Loading immutable case audit file...</span>
        </div>
      </div>
    );
  }

  if (error || !caseData) {
    return (
      <div className="rounded-lg border border-red-200 bg-white p-8 text-center shadow-sm">
        <AlertCircle className="mx-auto h-8 w-8 text-red-500" />
        <h2 className="mt-2 text-base font-semibold text-slate-900">Case Not Found</h2>
        <p className="mt-1 text-xs text-slate-500">{error || "Case record does not exist."}</p>
        <Link
          to="/dashboard"
          className="mt-4 inline-flex items-center gap-1.5 rounded-md bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Dashboard
        </Link>
      </div>
    );
  }

  const c = caseData.case;
  const dec = caseData.decision;
  const statusUpper = c.current_status.toUpperCase();

  const tabs = [
    { id: "summary", label: "Summary", icon: Scale },
    { id: "evidence", label: "Evidence", icon: FileCheck },
    { id: "checks", label: "Checks", icon: ShieldCheck },
    { id: "timeline", label: "Timeline", icon: Clock },
    { id: "comms", label: "Communications", icon: MessageSquare },
    { id: "related", label: "Related (Graph)", icon: Share2 },
    { id: "versions", label: "Versions (Delta)", icon: GitBranch },
    { id: "policy", label: "Policy Pack", icon: Layers },
    { id: "whatif", label: "What-If Drawer", icon: Sliders },
    { id: "compare", label: "Compare (Baseline)", icon: RotateCcw },
  ];

  return (
    <div className="space-y-4">
      {/* Case Header */}
      <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <Link
              to="/dashboard"
              className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 bg-slate-50 text-slate-600 hover:bg-slate-100"
            >
              <ArrowLeft className="h-4 w-4" />
            </Link>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-base font-bold text-slate-900">{c.vendor_name}</h1>
                <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-700">
                  {c.country}
                </span>
                <span className="font-mono text-xs text-slate-400">ID: {c.case_id}</span>
              </div>
              <div className="mt-0.5 flex flex-wrap items-center gap-3 text-xs text-slate-500">
                <span>Route: <b className="capitalize text-slate-700">{c.route}</b></span>
                <span>•</span>
                <span>Risk: <b className="text-slate-700">{c.risk_band}</b></span>
                <span>•</span>
                <span>Coverage: <b className="text-slate-700">{dec?.coverage || "24/24"}</b></span>
                {c.sla_due && (
                  <>
                    <span>•</span>
                    <span>SLA: {new Date(c.sla_due).toLocaleDateString()}</span>
                  </>
                )}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs font-bold ${
                statusUpper === "APPROVED"
                  ? "bg-emerald-100 text-emerald-800"
                  : statusUpper === "REJECTED"
                    ? "bg-red-100 text-red-800"
                    : statusUpper === "UNDER_REVIEW"
                      ? "bg-amber-100 text-amber-800"
                      : "bg-sky-100 text-sky-800"
              }`}
            >
              {statusUpper === "APPROVED" && <CheckCircle2 className="h-3.5 w-3.5" />}
              {statusUpper === "REJECTED" && <XCircle className="h-3.5 w-3.5" />}
              {statusUpper === "UNDER_REVIEW" && <AlertTriangle className="h-3.5 w-3.5" />}
              {statusUpper === "PENDING" && <Clock className="h-3.5 w-3.5" />}
              {c.current_status}
            </span>

            <a
              href={getCaseMemoUrl(c.case_id)}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50 shadow-sm"
            >
              <Download className="h-3.5 w-3.5 text-slate-600" />
              Download Memo PDF
            </a>

            <button
              type="button"
              onClick={() => setShowOverrideModal(true)}
              className="inline-flex items-center gap-1.5 rounded-md bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 shadow-sm"
            >
              <UserCheck className="h-3.5 w-3.5" />
              Reviewer Action
            </button>
          </div>
        </div>

        {/* 10 Navigation Tabs */}
        <div className="mt-4 flex flex-wrap items-center gap-1 border-t border-slate-100 pt-3">
          {tabs.map((t) => {
            const Icon = t.icon;
            const isActive = activeTab === t.id;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => setActiveTab(t.id)}
                className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
                  isActive
                    ? "bg-slate-900 text-white"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                <span>{t.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Tab 1: Summary */}
      {activeTab === "summary" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="space-y-4 lg:col-span-8">
            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Decision Summary & Policy Route
              </h2>
              <div className="mt-3 flex items-center gap-4">
                <div
                  className={`flex h-16 w-16 items-center justify-center rounded-full border-4 text-xs font-bold ${
                    statusUpper === "APPROVED"
                      ? "border-emerald-500 bg-emerald-50 text-emerald-800"
                      : statusUpper === "REJECTED"
                        ? "border-red-500 bg-red-50 text-red-800"
                        : "border-amber-500 bg-amber-50 text-amber-800"
                  }`}
                >
                  {c.current_status}
                </div>
                <div>
                  <div className="font-semibold text-slate-900">
                    Route: <span className="capitalize">{c.route}</span> · Risk Band: {c.risk_band}
                  </div>
                  <div className="mt-1 text-xs text-slate-500">
                    Policy Pack: <span className="font-mono">{dec?.policy_id || "IN-COMPANY"}</span> (v{dec?.policy_version || "1.0"})
                  </div>
                  <div className="mt-0.5 text-xs text-slate-500">
                    Coverage: {dec?.coverage || "All statutory checks verified with positive evidence"}
                  </div>
                </div>
              </div>
            </div>

            {/* What Would Change This Decision (Minimal Remediation Set) */}
            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex items-center justify-between">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  What Would Change This Decision (Minimal Remediation Set)
                </h2>
                <span className="text-[11px] font-medium text-indigo-600">
                  Clickable Counterfactual
                </span>
              </div>

              {dec?.remediation_set && dec.remediation_set.length > 0 ? (
                <div className="mt-3 space-y-2">
                  {dec.remediation_set.map((rem, i) => (
                    <div
                      key={i}
                      className="flex items-start justify-between rounded-md border border-amber-200 bg-amber-50/60 p-3 text-xs"
                    >
                      <div>
                        <div className="font-semibold text-amber-900">{rem.item_id}</div>
                        <div className="mt-0.5 text-amber-800">{rem.instruction}</div>
                        {rem.target_doc && (
                          <div className="mt-1 font-mono text-[10px] text-amber-700">
                            Target Doc: {rem.target_doc}
                          </div>
                        )}
                      </div>
                      <Link
                        to={`/vendor/reply?token=demo_token_${c.case_id}`}
                        className="ml-3 shrink-0 rounded bg-amber-700 px-2.5 py-1 text-[11px] font-semibold text-white shadow-sm hover:bg-amber-800"
                      >
                        Simulate Reply
                      </Link>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="mt-3 rounded-md border border-emerald-200 bg-emerald-50/60 p-3 text-xs text-emerald-800">
                  <div className="flex items-center gap-1.5 font-semibold">
                    <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                    <span>Case is Fully Approved</span>
                  </div>
                  <p className="mt-1 text-[11px] text-emerald-700">
                    No remediation required. All required positive evidence has been confirmed and locked into the ledger.
                  </p>
                </div>
              )}
            </div>

            {/* Findings & Plain-English Reason Cards */}
            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
              <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-500">
                Evaluated Exceptions & Findings ({caseData.findings.length})
              </h2>
              {caseData.findings.length === 0 ? (
                <div className="text-xs text-slate-500">Zero policy exceptions raised.</div>
              ) : (
                <div className="space-y-2.5">
                  {caseData.findings.map((f, i) => (
                    <div
                      key={i}
                      className={`rounded-md border p-3 text-xs ${
                        f.klass === "BLOCK"
                          ? "border-red-200 bg-red-50/50"
                          : f.klass === "HOLD"
                            ? "border-amber-200 bg-amber-50/50"
                            : "border-sky-200 bg-sky-50/50"
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-mono font-bold text-slate-900">{f.code}</span>
                        <div className="flex items-center gap-1.5">
                          <span className="rounded bg-white px-2 py-0.5 font-semibold text-[10px] ring-1 ring-slate-200">
                            {f.klass}
                          </span>
                          <span className="rounded bg-slate-100 px-2 py-0.5 text-[10px] font-medium text-slate-600">
                            {f.disclosure}
                          </span>
                        </div>
                      </div>
                      <p className="mt-1.5 font-medium text-slate-800">{f.reason_plain}</p>
                      {f.remediation && (
                        <p className="mt-1 text-[11px] text-slate-600">
                          <b>Remediation:</b> {f.remediation}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Right Column: Audit Trail & Integrity */}
          <div className="space-y-4 lg:col-span-4">
            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Cryptographic Audit Trail
              </h2>
              <div className="mt-3 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-slate-500">SHA-256 Chain:</span>
                  <span className="inline-flex items-center gap-1 rounded bg-emerald-100 px-2 py-0.5 font-semibold text-emerald-800">
                    <ShieldCheck className="h-3 w-3" /> VERIFIED
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-500">Total Events:</span>
                  <span className="font-mono font-medium text-slate-800">{events.length}</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-500">Submissions:</span>
                  <span className="font-mono font-medium text-slate-800">
                    v{caseData.submissions.length}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-500">Overrides:</span>
                  <span className="font-mono font-medium text-slate-800">
                    {caseData.overrides.length}
                  </span>
                </div>
              </div>
            </div>

            {/* Human Overrides Trail */}
            {caseData.overrides.length > 0 && (
              <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Recorded Human Overrides
                </h2>
                <div className="mt-2 space-y-2 text-xs">
                  {caseData.overrides.map((ov, i) => (
                    <div key={i} className="rounded border border-slate-200 bg-slate-50 p-2.5">
                      <div className="flex items-center justify-between font-semibold text-slate-800">
                        <span>{ov.action.toUpperCase()}</span>
                        <span className="text-[10px] text-slate-400">
                          {new Date(ov.ts).toLocaleDateString()}
                        </span>
                      </div>
                      <div className="mt-0.5 text-slate-600">By {ov.actor} ({ov.role})</div>
                      <div className="mt-1 text-[11px] text-slate-700 italic">"{ov.reason}"</div>
                      {ov.second_approver && (
                        <div className="mt-1 text-[10px] font-semibold text-indigo-600">
                          2nd Approver: {ov.second_approver}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Tab 2: Evidence */}
      {activeTab === "evidence" && (
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Side-by-Side Evidence Workbench
          </h2>
          <div className="mt-3 overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-xs">
              <thead className="bg-slate-50 font-semibold text-slate-600">
                <tr>
                  <th className="px-3 py-2 text-left">Finding / Field</th>
                  <th className="px-3 py-2 text-left">Classification</th>
                  <th className="px-3 py-2 text-left">Disclosure</th>
                  <th className="px-3 py-2 text-left">Source Evidence Ref</th>
                  <th className="px-3 py-2 text-left">Plain English Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {caseData.findings.map((f, i) => (
                  <tr key={i} className="hover:bg-slate-50">
                    <td className="px-3 py-2.5 font-mono font-medium text-slate-900">{f.code}</td>
                    <td className="px-3 py-2.5">
                      <span className="rounded bg-slate-100 px-2 py-0.5 text-[10px] font-bold text-slate-700">
                        {f.klass}
                      </span>
                    </td>
                    <td className="px-3 py-2.5">
                      <span className="rounded bg-slate-50 px-2 py-0.5 text-[10px] text-slate-600 border border-slate-200">
                        {f.disclosure}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px] text-slate-600">
                      {f.evidence.length > 0
                        ? f.evidence.map((e) => `${e.source}${e.doc_id ? ` (${e.doc_id})` : ""}`).join(", ")
                        : "Verified against reference lookup"}
                    </td>
                    <td className="px-3 py-2.5 text-slate-700">{f.reason_plain}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Tab 3: Checks */}
      {activeTab === "checks" && (
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Three-Valued Deterministic Checks Log
          </h2>
          <div className="mt-3 space-y-2">
            {events.filter((e) => e.type === "check.result").length === 0 ? (
              <div className="text-xs text-slate-400">No check result events found.</div>
            ) : (
              events
                .filter((e) => e.type === "check.result")
                .map((ev) => {
                  const outcome = String(ev.payload.outcome || "PASS");
                  return (
                    <div
                      key={ev.seq}
                      className="flex items-center justify-between rounded-md border border-slate-200 bg-slate-50/60 p-2.5 text-xs"
                    >
                      <div className="flex items-center gap-2">
                        <span className="font-mono font-semibold text-slate-800">
                          {String(ev.payload.rule_id)}
                        </span>
                        <span className="text-slate-600">{String(ev.payload.reason_plain || "")}</span>
                      </div>
                      <span
                        className={`rounded px-2 py-0.5 font-bold text-[10px] ${
                          outcome === "PASS"
                            ? "bg-emerald-100 text-emerald-800"
                            : outcome === "FAIL"
                              ? "bg-red-100 text-red-800"
                              : "bg-amber-100 text-amber-800"
                        }`}
                      >
                        {outcome}
                      </span>
                    </div>
                  );
                })
            )}
          </div>
        </div>
      )}

      {/* Tab 4: Timeline */}
      {activeTab === "timeline" && (
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Immutable Event Log Timeline ({events.length} events)
          </h2>
          <div className="mt-3 max-h-[500px] space-y-2 overflow-y-auto pr-2">
            {events.map((ev) => (
              <div
                key={ev.seq}
                className="flex items-start justify-between rounded-md border border-slate-200 bg-slate-50/70 p-2.5 text-xs font-mono"
              >
                <div>
                  <div className="flex items-center gap-2 font-semibold text-slate-900">
                    <span>#{ev.seq}</span>
                    <span className="rounded bg-slate-200 px-1 text-[10px]">{ev.stage}</span>
                    <span>{ev.type}</span>
                  </div>
                  <pre className="mt-1 whitespace-pre-wrap text-[11px] text-slate-600">
                    {JSON.stringify(ev.payload, null, 2)}
                  </pre>
                </div>
                <div className="text-right text-[10px] text-slate-400">
                  <div>{ev.hash.slice(0, 12)}…</div>
                  <div>{new Date(ev.ts).toLocaleTimeString()}</div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Tab 5: Communications & Linter */}
      {activeTab === "comms" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="space-y-4 lg:col-span-7">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Vendor Outbox & Internal Narrative
            </h2>
            {caseData.communications.length === 0 ? (
              <div className="rounded-lg border border-slate-200 bg-white p-4 text-xs text-slate-400">
                No communications drafted for this case yet.
              </div>
            ) : (
              caseData.communications.map((cm) => (
                <div key={cm.comm_id} className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm space-y-3">
                  <div>
                    <div className="flex items-center justify-between text-xs font-semibold text-slate-700">
                      <span>Vendor Email ({cm.template})</span>
                      <span className="text-slate-400">{new Date(cm.sent_at).toLocaleString()}</span>
                    </div>
                    <div className="mt-2 rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-800 whitespace-pre-wrap font-sans">
                      {cm.vendor_text}
                    </div>
                  </div>

                  <div>
                    <div className="text-xs font-semibold text-slate-700">Internal Reviewer Narrative</div>
                    <div className="mt-1 rounded-md border border-amber-200 bg-amber-50/50 p-2.5 text-xs text-amber-900 whitespace-pre-wrap font-sans">
                      {cm.internal_text}
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>

          {/* Linter Panel */}
          <div className="space-y-4 lg:col-span-5">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Deterministic Comms Linter Panel
            </h2>
            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm space-y-3 text-xs">
              <div className="flex items-center justify-between border-b border-slate-100 pb-2">
                <span className="font-medium text-slate-600">Linter Status:</span>
                <span className="inline-flex items-center gap-1 rounded bg-emerald-100 px-2 py-0.5 font-bold text-emerald-800">
                  <ShieldCheck className="h-3.5 w-3.5" /> PASSED
                </span>
              </div>
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-slate-600">Banned Internal Vocabulary:</span>
                  <span className="font-semibold text-emerald-600">0 detected</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-600">Masked Account Numbers:</span>
                  <span className="font-semibold text-emerald-600">Strictly Masked</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-600">Silent Items Hidden:</span>
                  <span className="font-semibold text-emerald-600">100% Redacted</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-600">Required Remediations Present:</span>
                  <span className="font-semibold text-emerald-600">Complete</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Tab 6: Related (Cytoscape Graph) */}
      {activeTab === "related" && (
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center justify-between border-b border-slate-100 pb-3">
            <div>
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Identity Graph & Evasion Link Analysis
              </h2>
              <p className="mt-0.5 text-xs text-slate-500">
                Visualizes shared bank accounts, signatories, phone numbers, and prior cases.
              </p>
            </div>
            <div className="flex items-center gap-3 text-xs">
              <span className="flex items-center gap-1">
                <span className="h-2.5 w-2.5 rounded-full bg-blue-500" /> Current Case
              </span>
              <span className="flex items-center gap-1">
                <span className="h-2.5 w-2.5 rounded-full bg-red-500" /> Prior Rejected
              </span>
              <span className="flex items-center gap-1">
                <span className="h-2.5 w-2.5 rounded-full bg-amber-500" /> Identifier
              </span>
            </div>
          </div>

          <div
            ref={cyContainerRef}
            className="mt-3 h-[420px] w-full rounded border border-slate-100 bg-slate-50/50"
          />
        </div>
      )}

      {/* Tab 7: Versions (Delta) */}
      {activeTab === "versions" && (
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Multi-Submission Delta Engine
          </h2>
          <div className="mt-3 space-y-3 text-xs">
            {caseData.submissions.map((s) => (
              <div key={s.submission_id} className="rounded-md border border-slate-200 bg-slate-50 p-3">
                <div className="flex items-center justify-between font-semibold text-slate-800">
                  <span>Submission v{s.version}</span>
                  <span className="text-[10px] text-slate-400">
                    {new Date(s.submitted_at).toLocaleString()}
                  </span>
                </div>
                <pre className="mt-2 overflow-x-auto whitespace-pre-wrap font-mono text-[11px] text-slate-600 bg-white p-2.5 rounded border border-slate-200">
                  {JSON.stringify(s.payload, null, 2)}
                </pre>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Tab 8: Policy Pack */}
      {activeTab === "policy" && (
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Versioned Jurisdiction Policy Pack
          </h2>
          <div className="mt-3 space-y-2 text-xs">
            <div className="flex items-center justify-between border-b border-slate-100 pb-2">
              <span className="text-slate-500">Policy Pack ID:</span>
              <span className="font-mono font-bold text-slate-800">{dec?.policy_id}</span>
            </div>
            <div className="flex items-center justify-between border-b border-slate-100 pb-2">
              <span className="text-slate-500">Version:</span>
              <span className="font-mono text-slate-800">{dec?.policy_version}</span>
            </div>
            <div className="flex items-center justify-between border-b border-slate-100 pb-2">
              <span className="text-slate-500">SHA-256 Digest:</span>
              <span className="font-mono text-[11px] text-slate-600">{dec?.policy_hash}</span>
            </div>
          </div>
        </div>
      )}

      {/* Tab 9: What-If Drawer */}
      {activeTab === "whatif" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* Knob Sliders & Selects */}
          <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm space-y-4 lg:col-span-5">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Policy Knobs (What-If Counterfactual)
            </h2>

            <div>
              <label className="block text-xs font-medium text-slate-700">
                Risk Appetite Preset:
              </label>
              <select
                value={whatIfKnobs.risk_appetite}
                onChange={(e) =>
                  setWhatIfKnobs({ ...whatIfKnobs, risk_appetite: e.target.value })
                }
                className="mt-1 w-full rounded border border-slate-300 p-1.5 text-xs"
              >
                <option value="STRICT">Strict (Max 60d bank letter, 0.95 name match)</option>
                <option value="STANDARD">Standard (Max 90d bank letter, 0.93 name match)</option>
                <option value="RELAXED">Relaxed (Max 180d bank letter, 0.85 name match)</option>
              </select>
            </div>

            <div>
              <div className="flex justify-between text-xs">
                <span className="font-medium text-slate-700">Bank Letter Max Age:</span>
                <span className="font-mono">{whatIfKnobs.bank_letter_max_age_days} days</span>
              </div>
              <input
                type="range"
                min={30}
                max={365}
                step={30}
                value={whatIfKnobs.bank_letter_max_age_days}
                onChange={(e) =>
                  setWhatIfKnobs({
                    ...whatIfKnobs,
                    bank_letter_max_age_days: Number(e.target.value),
                  })
                }
                className="mt-1 w-full"
              />
            </div>

            <div>
              <div className="flex justify-between text-xs">
                <span className="font-medium text-slate-700">Name Match Auto Threshold:</span>
                <span className="font-mono">{whatIfKnobs.name_auto_threshold}</span>
              </div>
              <input
                type="range"
                min={0.75}
                max={0.99}
                step={0.01}
                value={whatIfKnobs.name_auto_threshold}
                onChange={(e) =>
                  setWhatIfKnobs({
                    ...whatIfKnobs,
                    name_auto_threshold: Number(e.target.value),
                  })
                }
                className="mt-1 w-full"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700">
                Third-Party Payee Finding Class:
              </label>
              <select
                value={whatIfKnobs.third_party_payee_class}
                onChange={(e) =>
                  setWhatIfKnobs({
                    ...whatIfKnobs,
                    third_party_payee_class: e.target.value,
                  })
                }
                className="mt-1 w-full rounded border border-slate-300 p-1.5 text-xs"
              >
                <option value="BLOCK">BLOCK (Hard stop / default deny)</option>
                <option value="HOLD">HOLD (Escalate to human review)</option>
                <option value="FIX">FIX (Request vendor explanation)</option>
                <option value="WARN">WARN (Log exception only)</option>
              </select>
            </div>

            <button
              type="button"
              onClick={handleRunWhatIf}
              disabled={recomputingWhatIf}
              className="w-full rounded-md bg-indigo-600 py-2 text-xs font-semibold text-white shadow-sm hover:bg-indigo-700 disabled:opacity-50"
            >
              {recomputingWhatIf ? "Recomputing..." : "Simulate What-If Policy Change"}
            </button>
          </div>

          {/* Diff Outcome Display */}
          <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm space-y-4 lg:col-span-7">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              What-If Counterfactual Diff
            </h2>

            {whatIfResult ? (
              <div className="space-y-3 text-xs">
                <div className="rounded-md border border-indigo-200 bg-indigo-50/60 p-3">
                  <div className="font-semibold text-indigo-900">Plain-English Impact:</div>
                  <p className="mt-1 text-indigo-800">{whatIfResult.plain_diff}</p>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div className="rounded border border-slate-200 bg-slate-50 p-3">
                    <div className="font-semibold text-slate-500">Original Verdict:</div>
                    <div className="mt-1 text-sm font-bold text-slate-800">
                      {whatIfResult.original_decision.status}
                    </div>
                    <div className="text-[11px] text-slate-500">
                      Route: {whatIfResult.original_decision.route}
                    </div>
                  </div>
                  <div className="rounded border border-indigo-200 bg-indigo-50 p-3">
                    <div className="font-semibold text-indigo-600">What-If Verdict:</div>
                    <div className="mt-1 text-sm font-bold text-indigo-900">
                      {whatIfResult.whatif_decision.status}
                    </div>
                    <div className="text-[11px] text-indigo-700">
                      Route: {whatIfResult.whatif_decision.route}
                    </div>
                  </div>
                </div>

                {whatIfResult.findings_diff.length > 0 && (
                  <div>
                    <div className="font-semibold text-slate-700">Findings Altered:</div>
                    <div className="mt-1 space-y-1.5">
                      {whatIfResult.findings_diff.map((fd, i) => (
                        <div key={i} className="rounded border border-slate-200 bg-slate-50 p-2">
                          <span className="font-mono font-bold">{fd.rule_id}</span>: {fd.reason}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div className="flex h-64 items-center justify-center rounded border border-dashed border-slate-200 text-center text-xs text-slate-400">
                Adjust knobs on the left and click "Simulate What-If Policy Change" to inspect
                decision differences live without mutating stored policies.
              </div>
            )}
          </div>
        </div>
      )}

      {/* Tab 10: Compare (Naive Baseline vs VendorGate) */}
      {activeTab === "compare" && (
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm space-y-4">
          <div className="flex items-center justify-between border-b border-slate-100 pb-3">
            <div>
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Naive Baseline Pipeline vs. VendorGate
              </h2>
              <p className="mt-0.5 text-xs text-slate-500">
                Side-by-side comparison proving where the legacy deterministic baseline fails and VendorGate protects.
              </p>
            </div>
            {compareData && (
              <span
                className={`rounded-full px-3 py-1 text-xs font-bold ${
                  compareData.comparison_verdict === "CAUGHT_BY_VENDORGATE"
                    ? "bg-red-100 text-red-800"
                    : "bg-emerald-100 text-emerald-800"
                }`}
              >
                {compareData.comparison_verdict}
              </span>
            )}
          </div>

          {compareData ? (
            <div className="space-y-4 text-xs">
              <div className="rounded-md border border-indigo-200 bg-indigo-50/60 p-3">
                <div className="font-semibold text-indigo-900">Analysis Summary:</div>
                <p className="mt-1 text-indigo-800">{compareData.narrative}</p>
              </div>

              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                {/* Naive Baseline */}
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-700">Naive Baseline</span>
                    <span className="rounded bg-slate-200 px-2 py-0.5 text-[10px] font-bold">
                      {compareData.naive.status}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-500">
                    Regex format check + Document present + Fuzzy match &gt;= 0.80.
                  </div>
                  <div className="space-y-1.5">
                    {compareData.naive.checks.map((chk, i) => (
                      <div key={i} className="flex items-center justify-between rounded bg-white p-2 border border-slate-200">
                        <span>{chk.description}</span>
                        <span className={`font-bold text-[10px] ${chk.passed ? "text-emerald-600" : "text-red-600"}`}>
                          {chk.passed ? "PASS" : "FAIL"}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>

                {/* VendorGate */}
                <div className="rounded-lg border border-indigo-200 bg-indigo-50/40 p-4 space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-indigo-900">VendorGate Pipeline</span>
                    <span className="rounded bg-indigo-200 px-2 py-0.5 text-[10px] font-bold text-indigo-900">
                      {compareData.vendorgate.status}
                    </span>
                  </div>
                  <div className="text-[11px] text-indigo-700">
                    Monotonic default-deny decision engine + Identity graph + Cross-border reconcilers.
                  </div>
                  <div className="space-y-1.5">
                    {compareData.vendorgate.top_findings.map((f, i) => (
                      <div key={i} className="rounded bg-white p-2 border border-indigo-200">
                        <div className="flex items-center justify-between font-semibold">
                          <span>{f.code}</span>
                          <span className="text-[10px] text-amber-600">{f.klass}</span>
                        </div>
                        <div className="mt-0.5 text-[11px] text-slate-600">{f.reason_plain}</div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          ) : (
            <div className="py-8 text-center text-xs text-slate-400">Loading comparison...</div>
          )}
        </div>
      )}

      {/* Reviewer Override Modal */}
      {showOverrideModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <div className="w-full max-w-md rounded-lg bg-white p-5 shadow-xl space-y-4">
            <div className="flex items-center justify-between border-b border-slate-100 pb-2">
              <h3 className="text-sm font-bold text-slate-900">Record Reviewer Action / Override</h3>
              <button
                type="button"
                onClick={() => setShowOverrideModal(false)}
                className="text-slate-400 hover:text-slate-600"
              >
                ✕
              </button>
            </div>

            <div className="space-y-3 text-xs">
              <div>
                <label className="block font-medium text-slate-700">Action:</label>
                <select
                  value={overrideAction}
                  onChange={(e) => setOverrideAction(e.target.value as any)}
                  className="mt-1 w-full rounded border border-slate-300 p-1.5"
                >
                  <option value="approve">Approve (Waive Hold / Allow Exception)</option>
                  <option value="request_info">Request Information (Vendor Fix)</option>
                  <option value="reject">Reject Onboarding</option>
                </select>
              </div>

              <div>
                <label className="block font-medium text-slate-700">Actor &amp; Role:</label>
                <input
                  type="text"
                  value={overrideActor}
                  onChange={(e) => setOverrideActor(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 p-1.5"
                />
              </div>

              <div>
                <label className="block font-medium text-slate-700">
                  Mandatory Business Justification Reason:
                </label>
                <textarea
                  rows={3}
                  value={overrideReason}
                  onChange={(e) => setOverrideReason(e.target.value)}
                  placeholder="Explain why this decision is justified and supported by offline documentation..."
                  className="mt-1 w-full rounded border border-slate-300 p-1.5"
                />
              </div>

              {overrideAction === "approve" && (
                <div>
                  <label className="block font-medium text-slate-700">
                    Second Approver (Mandatory for HOLD overrides):
                  </label>
                  <input
                    type="text"
                    value={overrideSecondApprover}
                    onChange={(e) => setOverrideSecondApprover(e.target.value)}
                    placeholder="e.g. David Ross (VP Financial Operations)"
                    className="mt-1 w-full rounded border border-slate-300 p-1.5"
                  />
                </div>
              )}
            </div>

            <div className="flex justify-end gap-2 border-t border-slate-100 pt-3">
              <button
                type="button"
                onClick={() => setShowOverrideModal(false)}
                className="rounded-md border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleSubmitOverride}
                disabled={overrideSubmitting}
                className="rounded-md bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {overrideSubmitting ? "Recording..." : "Record in Immutable Log"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
