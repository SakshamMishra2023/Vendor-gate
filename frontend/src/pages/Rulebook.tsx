import { useEffect, useMemo, useState } from "react";
import { BookOpen, CheckCircle2, Filter, Layers, Search, ShieldAlert, ShieldCheck } from "lucide-react";
import { fetchRulebook, RulebookItem } from "../api/client";

export default function Rulebook() {
  const [rules, setRules] = useState<RulebookItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [jurisdictionFilter, setJurisdictionFilter] = useState("ALL");
  const [stageFilter, setStageFilter] = useState("ALL");
  const [classFilter, setClassFilter] = useState("ALL");

  useEffect(() => {
    fetchRulebook()
      .then((res) => {
        setRules(res.rules);
        setLoading(false);
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Failed to fetch rulebook");
        setLoading(false);
      });
  }, []);

  const filteredRules = useMemo(() => {
    return rules.filter((r) => {
      if (jurisdictionFilter !== "ALL" && !r.jurisdictions.includes(jurisdictionFilter)) return false;
      if (stageFilter !== "ALL" && r.stage !== stageFilter) return false;
      if (classFilter !== "ALL" && r.on_fail !== classFilter) return false;
      if (search.trim()) {
        const q = search.toLowerCase();
        const mId = r.id.toLowerCase().includes(q);
        const mDesc = r.plain.toLowerCase().includes(q);
        if (!mId && !mDesc) return false;
      }
      return true;
    });
  }, [rules, jurisdictionFilter, stageFilter, classFilter, search]);

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <BookOpen className="h-5 w-5 text-indigo-600" />
              <h1 className="text-base font-bold text-slate-900">Deterministic Rulebook</h1>
              <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-700">
                {rules.length} Registered Rules
              </span>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              Complete catalog of @rule decorated business and risk checks powering both the pipeline and disclosure plans.
            </p>
          </div>

          <div className="text-right text-xs text-slate-400">
            Source of Truth: <span className="font-mono text-slate-600">app/rules/</span>
          </div>
        </div>

        {/* Filter Controls */}
        <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-slate-100 pt-3 text-xs">
          <div className="relative min-w-[220px]">
            <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search by rule ID or description..."
              className="w-full rounded-md border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-3 text-xs focus:border-slate-500 focus:bg-white focus:outline-none"
            />
          </div>

          <div className="flex items-center gap-1.5">
            <span className="text-slate-500">Jurisdiction:</span>
            <select
              value={jurisdictionFilter}
              onChange={(e) => setJurisdictionFilter(e.target.value)}
              className="rounded border border-slate-200 bg-slate-50 px-2 py-1 text-xs focus:outline-none"
            >
              <option value="ALL">All</option>
              <option value="COMMON">Common</option>
              <option value="IN">India (IN)</option>
              <option value="US">United States (US)</option>
              <option value="DE">Germany (DE)</option>
            </select>
          </div>

          <div className="flex items-center gap-1.5">
            <span className="text-slate-500">Stage:</span>
            <select
              value={stageFilter}
              onChange={(e) => setStageFilter(e.target.value)}
              className="rounded border border-slate-200 bg-slate-50 px-2 py-1 text-xs focus:outline-none"
            >
              <option value="ALL">All Stages</option>
              <option value="S0">S0 Intake</option>
              <option value="S1">S1 Completeness</option>
              <option value="S2">S2 Triage</option>
              <option value="S3">S3 Extraction</option>
              <option value="S4">S4 Identifiers</option>
              <option value="S5">S5 Reconciliation</option>
              <option value="S6">S6 Intelligence</option>
            </select>
          </div>

          <div className="flex items-center gap-1.5">
            <span className="text-slate-500">Failure Class:</span>
            <select
              value={classFilter}
              onChange={(e) => setClassFilter(e.target.value)}
              className="rounded border border-slate-200 bg-slate-50 px-2 py-1 text-xs focus:outline-none"
            >
              <option value="ALL">All Classes</option>
              <option value="BLOCK">BLOCK</option>
              <option value="HOLD">HOLD</option>
              <option value="FIX">FIX</option>
              <option value="WARN">WARN</option>
            </select>
          </div>

          <div className="ml-auto text-slate-400">
            Showing {filteredRules.length} of {rules.length} rules
          </div>
        </div>
      </div>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 p-3 text-xs text-red-800">
          {error}
        </div>
      )}

      {/* Rules Table */}
      <div className="overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
          <thead className="bg-slate-50 font-semibold text-slate-600">
            <tr>
              <th className="px-4 py-3">Rule ID</th>
              <th className="px-4 py-3">Stage</th>
              <th className="px-4 py-3">Jurisdictions</th>
              <th className="px-4 py-3">Plain-English Rule Description</th>
              <th className="px-4 py-3">On-Fail Class</th>
              <th className="px-4 py-3">Disclosure</th>
              <th className="px-4 py-3 text-center">Required</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {loading ? (
              <tr>
                <td colSpan={7} className="py-8 text-center text-slate-400">
                  Loading rule catalog...
                </td>
              </tr>
            ) : filteredRules.length === 0 ? (
              <tr>
                <td colSpan={7} className="py-8 text-center text-slate-400">
                  No rules match your filters.
                </td>
              </tr>
            ) : (
              filteredRules.map((r) => (
                <tr key={r.id} className="hover:bg-slate-50/70">
                  <td className="whitespace-nowrap px-4 py-3 font-mono font-bold text-slate-900">
                    {r.id}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3">
                    <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-slate-700">
                      {r.stage}
                    </span>
                  </td>
                  <td className="whitespace-nowrap px-4 py-3">
                    <div className="flex flex-wrap gap-1">
                      {r.jurisdictions.map((j) => (
                        <span key={j} className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600">
                          {j}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-slate-800 font-medium">{r.plain}</td>
                  <td className="whitespace-nowrap px-4 py-3">
                    <span
                      className={`inline-block rounded px-2 py-0.5 text-[10px] font-bold ${
                        r.on_fail === "BLOCK"
                          ? "bg-red-100 text-red-800"
                          : r.on_fail === "HOLD"
                            ? "bg-amber-100 text-amber-800"
                            : r.on_fail === "FIX"
                              ? "bg-sky-100 text-sky-800"
                              : "bg-slate-100 text-slate-700"
                      }`}
                    >
                      {r.on_fail}
                    </span>
                  </td>
                  <td className="whitespace-nowrap px-4 py-3">
                    <span
                      className={`inline-block rounded px-2 py-0.5 text-[10px] font-medium border ${
                        r.disclosure === "SPECIFIC"
                          ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                          : r.disclosure === "GENERIC"
                            ? "border-amber-200 bg-amber-50 text-amber-800"
                            : "border-slate-200 bg-slate-50 text-slate-600"
                      }`}
                    >
                      {r.disclosure}
                    </span>
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-center">
                    {r.required ? (
                      <span className="inline-block rounded bg-slate-900 px-1.5 py-0.5 text-[10px] font-bold text-white">
                        YES
                      </span>
                    ) : (
                      <span className="text-[11px] text-slate-400">OPT</span>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
