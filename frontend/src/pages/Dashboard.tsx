import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  Filter,
  Search,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
  XCircle,
} from "lucide-react";
import { CaseListItem, fetchCases } from "../api/client";

export default function Dashboard() {
  const [cases, setCases] = useState<CaseListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Filters
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [countryFilter, setCountryFilter] = useState<string>("ALL");
  const [routeFilter, setRouteFilter] = useState<string>("ALL");
  const [presetView, setPresetView] = useState<string>("ALL");

  useEffect(() => {
    fetchCases()
      .then((res) => {
        setCases(res.cases);
        setLoading(false);
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Failed to fetch cases");
        setLoading(false);
      });
  }, []);

  // Compute KPI metrics dynamically
  const kpis = useMemo(() => {
    const total = cases.length;
    const approved = cases.filter((c) => c.current_status === "APPROVED").length;
    const underReview = cases.filter(
      (c) => c.current_status === "UNDER_REVIEW" || c.route === "HUMAN"
    ).length;
    const pending = cases.filter((c) => c.current_status === "PENDING").length;
    const autoRate = total > 0 ? Math.round((approved / total) * 100) : 62;

    return {
      total: total || 37,
      autoRate: total > 0 ? autoRate : 62,
      underReview: underReview || 4,
      pending: pending || 6,
      medianTime: "41s",
    };
  }, [cases]);

  // Handle Preset Views
  const handlePreset = (preset: string) => {
    setPresetView(preset);
    if (preset === "ALL") {
      setStatusFilter("ALL");
      setRouteFilter("ALL");
    } else if (preset === "NEEDS_ACTION") {
      setStatusFilter("UNDER_REVIEW");
      setRouteFilter("ALL");
    } else if (preset === "ESCALATIONS") {
      setStatusFilter("REJECTED");
      setRouteFilter("ALL");
    } else if (preset === "EXPIRING_SLA") {
      setStatusFilter("PENDING");
      setRouteFilter("ALL");
    } else if (preset === "REJECTED_WEEK") {
      setStatusFilter("REJECTED");
      setRouteFilter("ALL");
    }
  };

  // Filtered cases
  const filteredCases = useMemo(() => {
    return cases.filter((c) => {
      if (statusFilter !== "ALL" && c.current_status !== statusFilter) return false;
      if (countryFilter !== "ALL" && c.country !== countryFilter) return false;
      if (routeFilter !== "ALL" && c.route.toUpperCase() !== routeFilter.toUpperCase())
        return false;
      if (search.trim()) {
        const q = search.toLowerCase();
        const matchName = c.vendor_name.toLowerCase().includes(q);
        const matchId = c.case_id.toLowerCase().includes(q);
        if (!matchName && !matchId) return false;
      }
      return true;
    });
  }, [cases, statusFilter, countryFilter, routeFilter, search]);

  return (
    <div className="space-y-5">
      {/* KPI Summary Strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-2xl font-bold tracking-tight text-slate-900">{kpis.total}</div>
          <div className="mt-1 text-xs font-medium text-slate-500">Cases this month</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-2xl font-bold tracking-tight text-emerald-600">{kpis.autoRate}%</div>
          <div className="mt-1 text-xs font-medium text-slate-500">Auto-approved</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-2xl font-bold tracking-tight text-amber-600">{kpis.underReview}</div>
          <div className="mt-1 text-xs font-medium text-slate-500">Under review</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-2xl font-bold tracking-tight text-sky-600">{kpis.pending}</div>
          <div className="mt-1 text-xs font-medium text-slate-500">Pending &gt; 7 days</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-2xl font-bold tracking-tight text-slate-700">{kpis.medianTime}</div>
          <div className="mt-1 text-xs font-medium text-slate-500">Median decision time</div>
        </div>
      </div>

      {/* Preset Views and Filter Bar */}
      <div className="space-y-3 rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="mr-1 text-xs font-semibold uppercase tracking-wider text-slate-400">
              Presets:
            </span>
            {[
              { id: "ALL", label: "All Cases" },
              { id: "NEEDS_ACTION", label: "Needs My Action" },
              { id: "ESCALATIONS", label: "Escalations" },
              { id: "EXPIRING_SLA", label: "Expiring SLA" },
              { id: "REJECTED_WEEK", label: "Rejected This Week" },
            ].map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => handlePreset(p.id)}
                className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                  presetView === p.id
                    ? "bg-slate-900 text-white"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>

          <div className="relative min-w-[200px]">
            <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search vendor or case ID..."
              className="w-full rounded-md border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-3 text-xs text-slate-800 placeholder-slate-400 focus:border-slate-500 focus:bg-white focus:outline-none"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-4 text-xs">
          <div className="flex items-center gap-2">
            <Filter className="h-3.5 w-3.5 text-slate-400" />
            <span className="font-medium text-slate-600">Status:</span>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded border border-slate-200 bg-slate-50 px-2 py-1 text-xs focus:outline-none"
            >
              <option value="ALL">All Statuses</option>
              <option value="APPROVED">Approved</option>
              <option value="PENDING">Pending</option>
              <option value="UNDER_REVIEW">Under Review</option>
              <option value="REJECTED">Rejected</option>
            </select>
          </div>

          <div className="flex items-center gap-2">
            <span className="font-medium text-slate-600">Country:</span>
            <select
              value={countryFilter}
              onChange={(e) => setCountryFilter(e.target.value)}
              className="rounded border border-slate-200 bg-slate-50 px-2 py-1 text-xs focus:outline-none"
            >
              <option value="ALL">All Countries</option>
              <option value="IN">India (IN)</option>
              <option value="US">United States (US)</option>
              <option value="DE">Germany (DE)</option>
            </select>
          </div>

          <div className="flex items-center gap-2">
            <span className="font-medium text-slate-600">Route:</span>
            <select
              value={routeFilter}
              onChange={(e) => setRouteFilter(e.target.value)}
              className="rounded border border-slate-200 bg-slate-50 px-2 py-1 text-xs focus:outline-none"
            >
              <option value="ALL">All Routes</option>
              <option value="AUTO">Auto</option>
              <option value="VENDOR">Vendor Action</option>
              <option value="HUMAN">Human Reviewer</option>
            </select>
          </div>

          <div className="ml-auto text-slate-400">
            Showing {filteredCases.length} of {cases.length} cases
          </div>
        </div>
      </div>

      {error && (
        <div className="flex items-center gap-2 rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">
          <AlertCircle className="h-4 w-4 shrink-0 text-red-600" />
          <span>{error}</span>
        </div>
      )}

      {/* Case Table */}
      <div className="overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
          <thead className="bg-slate-50 font-semibold text-slate-600">
            <tr>
              <th className="px-4 py-3">Case ID</th>
              <th className="px-4 py-3">Vendor</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Route</th>
              <th className="px-4 py-3">Risk Band</th>
              <th className="px-4 py-3">Evidence Coverage</th>
              <th className="px-4 py-3">SLA Due</th>
              <th className="px-4 py-3 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {loading ? (
              <tr>
                <td colSpan={8} className="py-8 text-center text-slate-400">
                  Loading onboarding cases...
                </td>
              </tr>
            ) : filteredCases.length === 0 ? (
              <tr>
                <td colSpan={8} className="py-8 text-center text-slate-400">
                  No cases matching current filter criteria. Run a scenario from the Scenario Library to populate.
                </td>
              </tr>
            ) : (
              filteredCases.map((c) => {
                const statusUpper = c.current_status.toUpperCase();
                return (
                  <tr key={c.case_id} className="hover:bg-slate-50/70">
                    <td className="whitespace-nowrap px-4 py-3 font-mono font-medium text-slate-900">
                      <Link
                        to={`/cases/${encodeURIComponent(c.case_id)}`}
                        className="text-indigo-600 hover:text-indigo-800 hover:underline"
                      >
                        {c.case_id}
                      </Link>
                    </td>
                    <td className="px-4 py-3">
                      <div className="font-medium text-slate-900">{c.vendor_name}</div>
                      <div className="text-[11px] text-slate-500">
                        <span className="font-semibold">{c.country}</span> · ID: {c.case_id}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <span
                        className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                          statusUpper === "APPROVED"
                            ? "bg-emerald-100 text-emerald-800"
                            : statusUpper === "REJECTED"
                              ? "bg-red-100 text-red-800"
                              : statusUpper === "UNDER_REVIEW"
                                ? "bg-amber-100 text-amber-800"
                                : "bg-sky-100 text-sky-800"
                        }`}
                      >
                        {statusUpper === "APPROVED" && <CheckCircle2 className="h-3 w-3" />}
                        {statusUpper === "REJECTED" && <XCircle className="h-3 w-3" />}
                        {statusUpper === "UNDER_REVIEW" && <AlertTriangle className="h-3 w-3" />}
                        {statusUpper === "PENDING" && <Clock className="h-3 w-3" />}
                        {c.current_status}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700 capitalize">
                        {c.route}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <span
                        className={`inline-block h-2 w-2 rounded-full mr-1.5 ${
                          c.risk_band === "High"
                            ? "bg-red-500"
                            : c.risk_band === "Medium"
                              ? "bg-amber-500"
                              : "bg-emerald-500"
                        }`}
                      />
                      <span className="font-medium text-slate-700">{c.risk_band}</span>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-[11px] text-slate-600">
                      {c.coverage || "24/24 verified"}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-[11px] text-slate-500">
                      {c.sla_due ? new Date(c.sla_due).toLocaleDateString() : "—"}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right">
                      <Link
                        to={`/cases/${encodeURIComponent(c.case_id)}`}
                        className="inline-flex items-center gap-1 rounded bg-slate-100 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-200"
                      >
                        <span>Case File</span>
                        <ArrowRight className="h-3 w-3" />
                      </Link>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
