import { Link, NavLink, Outlet } from "react-router-dom";
import { roleTitle, useAuth } from "../auth";
import type { Role } from "../types";
import { Badge } from "./ui";

export function Logo({ dark = false }: { dark?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <svg width="30" height="30" viewBox="0 0 32 32" aria-hidden>
        <rect width="32" height="32" rx="7" fill={dark ? "#12251D" : "#B58A43"} />
        <path d="M9 17l5 5 9-11" stroke={dark ? "#D9B877" : "#12251D"} strokeWidth="3" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <span className={`font-serif text-2xl font-bold ${dark ? "text-ink" : "text-cream"}`}>CoGrade</span>
    </div>
  );
}

const LINKS: Record<Role, { to: string; label: string; end?: boolean }[]> = {
  admin: [{ to: "/", label: "Teachers", end: true }, { to: "/ai", label: "AI engine" }],
  chairman: [{ to: "/", label: "Dashboard", end: true }, { to: "/exams", label: "Exams" }, { to: "/results", label: "Results" }, { to: "/team", label: "Team" }, { to: "/setup", label: "Setup" }],
  teacher: [{ to: "/", label: "Dashboard", end: true }, { to: "/exams", label: "Exams" }, { to: "/ai", label: "AI engine" }],
};

export default function Layout() {
  const { user, signOut, system } = useAuth();
  if (!user) return null;
  return (
    <div className="min-h-screen lg:flex">
      <aside className="bg-ink text-cream lg:fixed lg:inset-y-0 lg:flex lg:w-64 lg:flex-col">
        <div className="flex items-center justify-between px-5 py-4 lg:block lg:py-6">
          <Logo />
          <button onClick={signOut} className="text-xs text-cream/70 underline lg:hidden">Sign out</button>
        </div>
        <nav className="flex gap-1 overflow-x-auto px-3 pb-3 lg:flex-1 lg:flex-col lg:pb-0" aria-label="Main">
          {LINKS[user.role].map((l) => (
            <NavLink key={l.to} to={l.to} end={l.end}
              className={({ isActive }) => `whitespace-nowrap rounded-md px-3 py-2 text-sm font-medium ${isActive ? "bg-ink-700 text-gold-300" : "text-cream/80 hover:bg-ink-800"}`}>
              {l.label}
            </NavLink>
          ))}
        </nav>
        <div className="hidden border-t border-ink-700 p-4 lg:block">
          <p className="truncate text-sm font-semibold">{user.name}</p>
          <p className="text-xs text-gold-300">{user.staff_id}</p>
          <p className="mb-2 text-xs text-cream/70">{roleTitle(user)}</p>
          {user.role === "chairman" && <p className="mb-2 text-xs text-gold-300">View-only on papers and marks</p>}
          <button onClick={signOut} className="text-xs text-cream/70 underline hover:text-cream">Sign out</button>
        </div>
      </aside>
      <main className="min-w-0 flex-1 lg:ml-64">
        {user.role !== "admin" && user.role !== "chairman" && (
          <div className="flex flex-wrap items-center justify-end gap-2 border-b border-cream-300 px-4 py-2 sm:px-8">
            {system?.engine ? (
              <Link to="/ai" title="Change the AI engine">
                <Badge tone={system.reads_handwriting ? "ok" : "warn"}>
                  AI engine: {system.engine}{system.source ? ` · ${system.source}` : ""}{system.reader && system.reader !== "ai" ? ` · reads with ${system.reader}` : ""}{system.reads_handwriting ? "" : " · cannot read handwriting"}
                </Badge>
              </Link>
            ) : system?.error ? <Link to="/ai"><Badge tone="bad">AI engine unavailable: fix it here</Badge></Link> : null}
          </div>
        )}
        <div className="mx-auto max-w-6xl px-4 py-6 sm:px-8 sm:py-8"><Outlet /></div>
      </main>
    </div>
  );
}
