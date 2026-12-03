import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import CaseFile from "./pages/CaseFile";
import Dashboard from "./pages/Dashboard";
import ExtractionLab from "./pages/ExtractionLab";
import LiveRun from "./pages/LiveRun";
import Preflight from "./pages/Preflight";
import Rulebook from "./pages/Rulebook";
import Scenarios from "./pages/Scenarios";
import VendorReply from "./pages/VendorReply";

export default function App() {
  const navItems = [
    { to: "/", label: "Live Run" },
    { to: "/dashboard", label: "Dashboard" },
    { to: "/scenarios", label: "Scenario Library" },
    { to: "/rulebook", label: "Rulebook" },
    { to: "/lab", label: "Extraction Lab" },
    { to: "/vendor/reply", label: "Vendor Portal" },
    { to: "/preflight", label: "Pre-flight" },
  ];

  return (
    <BrowserRouter>
      <div className="min-h-screen bg-slate-50 text-slate-900">
        <header className="border-b border-slate-200 bg-white sticky top-0 z-30 shadow-xs">
          <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3">
            <div className="flex items-center gap-6">
              <div className="flex items-center gap-2">
                <span className="inline-flex h-7 w-7 items-center justify-center rounded-md bg-slate-900 text-xs font-bold text-white shadow-xs">
                  VG
                </span>
                <span className="text-sm font-bold tracking-tight text-slate-900">VendorGate</span>
              </div>
              <nav className="flex flex-wrap items-center gap-1">
                {navItems.map((item) => (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.to === "/"}
                    className={({ isActive }) =>
                      `rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
                        isActive
                          ? "bg-slate-900 text-white"
                          : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                      }`
                    }
                  >
                    {item.label}
                  </NavLink>
                ))}
              </nav>
            </div>
            <span className="hidden text-[11px] font-semibold text-slate-500 sm:inline">
              AI reads &amp; writes · Plain code decides
            </span>
          </div>
        </header>

        <main className="mx-auto max-w-7xl px-4 py-5">
          <Routes>
            <Route path="/" element={<LiveRun />} />
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/cases/:caseId" element={<CaseFile />} />
            <Route path="/scenarios" element={<Scenarios />} />
            <Route path="/rulebook" element={<Rulebook />} />
            <Route path="/lab" element={<ExtractionLab />} />
            <Route path="/vendor/reply" element={<VendorReply />} />
            <Route path="/preflight" element={<Preflight />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  );
}
