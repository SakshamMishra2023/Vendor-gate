import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  Layers,
  Play,
  RotateCcw,
  Shield,
  ShieldAlert,
  ShieldCheck,
  XCircle,
  Zap,
} from "lucide-react";
import {
  fetchScenarios,
  runAllScenarios,
  runScenario,
  ScenarioItem,
} from "../api/client";

export default function Scenarios() {
  const navigate = useNavigate();
  const [scenarios, setScenarios] = useState<ScenarioItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [runningId, setRunningId] = useState<string | null>(null);
  const [runningAll, setRunningAll] = useState(false);
  const [suiteResults, setSuiteResults] = useState<any | null>(null);

  useEffect(() => {
    fetchScenarios()
      .then((res) => {
        setScenarios(res.scenarios);
        setLoading(false);
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Failed to load scenarios");
        setLoading(false);
      });
  }, []);

  const handleRunSingle = async (sid: string) => {
    setRunningId(sid);
    try {
      const res = await runScenario(sid, "REPLAY");
      navigate(`/?run=${encodeURIComponent(res.run_id)}`);
    } catch (err) {
      alert(err instanceof Error ? err.message : "Scenario execution failed");
      setRunningId(null);
    }
  };

  const handleRunAllSuite = async () => {
    setRunningAll(true);
    setSuiteResults(null);
    try {
      const res = await runAllScenarios("REPLAY");
      setSuiteResults(res);
    } catch (err) {
      alert(err instanceof Error ? err.message : "Golden suite execution failed");
    } finally {
      setRunningAll(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Header with Batch Golden Suite Button */}
      <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <Layers className="h-5 w-5 text-indigo-600" />
              <h1 className="text-base font-bold text-slate-900">Scenario Library &amp; Test Suite</h1>
              <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
                11 Golden Scenarios
              </span>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              Deterministic test fixtures covering clean paths, edge cases, and adversarial exploits. Every scenario carries an explicit attacker-intent line.
            </p>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleRunAllSuite}
              disabled={runningAll}
              className="inline-flex items-center gap-2 rounded-md bg-indigo-600 px-3.5 py-2 text-xs font-bold text-white shadow-sm hover:bg-indigo-700 disabled:opacity-50"
            >
              <Zap className="h-4 w-4" />
              {runningAll ? "Executing Golden Suite..." : "Run All (Golden Suite)"}
            </button>
          </div>
        </div>

        {/* Golden Suite Batch Results Grid */}
        {suiteResults && (
          <div className="mt-4 rounded-md border border-indigo-200 bg-indigo-50/50 p-4 space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <CheckCircle2 className="h-5 w-5 text-emerald-600" />
                <span className="font-bold text-slate-900">
                  Golden Suite Execution Results ({suiteResults.passed}/{suiteResults.total} Passed)
                </span>
              </div>
              <span className="font-mono text-xs text-indigo-700">Mode: {suiteResults.mode}</span>
            </div>

            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-indigo-100 text-xs">
                <thead>
                  <tr className="text-left font-semibold text-slate-600">
                    <th className="py-1.5 px-2">Scenario</th>
                    <th className="py-1.5 px-2">Expected Status</th>
                    <th className="py-1.5 px-2">Actual Status</th>
                    <th className="py-1.5 px-2">Route</th>
                    <th className="py-1.5 px-2">Latency</th>
                    <th className="py-1.5 px-2 text-right">Match</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-indigo-100">
                  {suiteResults.results.map((r: any, idx: number) => (
                    <tr key={idx} className="hover:bg-white/60">
                      <td className="py-2 px-2 font-medium text-slate-900">{r.title}</td>
                      <td className="py-2 px-2 font-mono">{r.expected_status}</td>
                      <td className="py-2 px-2 font-mono font-bold text-slate-800">{r.actual_status}</td>
                      <td className="py-2 px-2 capitalize">{r.route}</td>
                      <td className="py-2 px-2 font-mono">{r.duration_ms}ms</td>
                      <td className="py-2 px-2 text-right">
                        {r.matched ? (
                          <span className="inline-flex items-center gap-1 font-bold text-emerald-700">
                            <CheckCircle2 className="h-3.5 w-3.5" /> MATCH
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 font-bold text-red-600">
                            <XCircle className="h-3.5 w-3.5" /> FAIL
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 p-3 text-xs text-red-800">
          {error}
        </div>
      )}

      {/* Scenario Cards Grid */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
        {loading ? (
          <div className="col-span-full py-12 text-center text-xs text-slate-400">
            Loading scenario catalog...
          </div>
        ) : (
          scenarios.map((sc) => {
            const isAdversarial = sc.category === "Adversarial";
            return (
              <div
                key={sc.id}
                className={`flex flex-col justify-between rounded-lg border bg-white p-4 shadow-sm transition-all hover:shadow ${
                  isAdversarial ? "border-amber-200" : "border-slate-200"
                }`}
              >
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-bold text-slate-700">
                      {sc.country}
                    </span>
                    <span
                      className={`rounded px-2 py-0.5 text-[10px] font-bold ${
                        sc.expected_status === "APPROVED"
                          ? "bg-emerald-100 text-emerald-800"
                          : sc.expected_status === "REJECTED"
                            ? "bg-red-100 text-red-800"
                            : "bg-amber-100 text-amber-800"
                      }`}
                    >
                      Exp: {sc.expected_status}
                    </span>
                  </div>

                  <h3 className="text-sm font-bold text-slate-900">{sc.title}</h3>

                  <p className="text-xs text-slate-600">{sc.narrative}</p>

                  <div className="rounded-md border border-slate-100 bg-slate-50 p-2.5 text-xs">
                    <span className="font-semibold text-slate-700">Attacker Intent: </span>
                    <span className="text-slate-600 italic">{sc.attacker_intent}</span>
                  </div>
                </div>

                <div className="mt-4 border-t border-slate-100 pt-3">
                  <button
                    type="button"
                    onClick={() => handleRunSingle(sc.id)}
                    disabled={runningId === sc.id}
                    className="flex w-full items-center justify-center gap-1.5 rounded-md bg-slate-900 py-2 text-xs font-semibold text-white shadow-sm hover:bg-slate-800 disabled:opacity-50"
                  >
                    <Play className="h-3.5 w-3.5" />
                    {runningId === sc.id ? "Streaming in Live Run..." : "Run in Live Run View"}
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
