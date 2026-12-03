import { Activity, BarChart3, BookOpen, FlaskConical, GitBranch, History, LayoutDashboard, LogOut, Menu, Search, ScrollText, Server, Settings, ShieldAlert, Target, X } from "lucide-react";
import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { usePoll } from "../hooks/usePoll";
import { api, getUser, logout } from "../services/api";
import type { OverviewStats, SystemStatus } from "../types";

const NAV = [
  { group: "Operate", items: [
    { to: "/", label: "Overview", icon: LayoutDashboard },
    { to: "/cluster", label: "Cluster health", icon: Server },
    { to: "/incidents", label: "Active incidents", icon: ShieldAlert, badge: true },
    { to: "/history", label: "Incident history", icon: History },
  ] },
  { group: "Investigate", items: [
    { to: "/evidence", label: "Evidence explorer", icon: Search },
    { to: "/metrics", label: "Metrics", icon: BarChart3 },
    { to: "/logs", label: "Logs", icon: ScrollText },
    { to: "/traces", label: "Traces", icon: GitBranch },
    { to: "/knowledge", label: "Knowledge base", icon: BookOpen },
  ] },
  { group: "Validate", items: [
    { to: "/fault-lab", label: "Fault lab", icon: FlaskConical },
    { to: "/evaluation", label: "Evaluation", icon: Target },
    { to: "/settings", label: "Settings", icon: Settings },
  ] },
];

export function Layout() {
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const user = getUser();
  const { data: stats } = usePoll(() => api.get<OverviewStats>("/stats/overview"), 10000);
  const { data: status, error: statusError } = usePoll(() => api.get<SystemStatus>("/system/status"), 20000);

  return (
    <div className="min-h-screen md:flex">
      <header className="flex items-center justify-between border-b border-line bg-surface px-4 py-3 md:hidden">
        <span className="flex items-center gap-2 font-semibold"><Activity size={18} className="text-accent" aria-hidden /> RootCause Copilot</span>
        <button type="button" aria-label={open ? "Close menu" : "Open menu"} onClick={() => setOpen(!open)}>{open ? <X size={20} /> : <Menu size={20} />}</button>
      </header>

      <aside className={`${open ? "block" : "hidden"} border-r border-line bg-surface md:sticky md:top-0 md:flex md:h-screen md:w-60 md:shrink-0 md:flex-col`}>
        <div className="hidden items-center gap-2 px-4 py-4 font-semibold md:flex">
          <Activity size={18} className="text-accent" aria-hidden /> RootCause Copilot
        </div>
        <nav className="flex-1 overflow-y-auto px-2 py-2">
          {NAV.map((section) => (
            <div key={section.group} className="mb-2">
              <div className="px-2 pb-1 text-xs font-medium text-muted">{section.group}</div>
              {section.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === "/"}
                  onClick={() => setOpen(false)}
                  className={({ isActive }) => `flex items-center gap-2.5 rounded-md px-2 py-1 text-sm ${isActive ? "bg-raised font-medium text-ink" : "text-ink2 hover:bg-raised"}`}
                >
                  <item.icon size={16} aria-hidden />
                  <span className="flex-1">{item.label}</span>
                  {item.badge && !!stats?.open_total && (
                    <span className="tabular rounded-full bg-critical px-1.5 text-xs font-medium text-white" aria-label={`${stats.open_total} open`}>{stats.open_total}</span>
                  )}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="border-t border-line px-4 py-3 text-xs text-ink2">
          <div className="mb-2">Runtime: <span className="font-medium text-ink">{status?.runtime ?? (statusError ? "unavailable" : "…")}</span></div>
          <div className="flex items-center justify-between gap-2">
            <span className="truncate">{user?.username} · {user?.role}</span>
            <button type="button" aria-label="Sign out" title="Sign out" onClick={() => { logout(); navigate("/login"); }} className="hover:text-ink"><LogOut size={15} /></button>
          </div>
        </div>
      </aside>

      <main className="min-w-0 flex-1 p-4 md:p-6">
        <div className="mx-auto max-w-7xl"><Outlet /></div>
      </main>
    </div>
  );
}
