import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { roleLabel, useAuth } from "../auth";
import { api } from "../api";
import { EXAM_STATUS, Empty, PageHeader, Spinner } from "../components/ui";
import type { Dashboard as Data } from "../types";

function Tile({ label, value, tone }: { label: string; value: number; tone?: "warn" | "ok" }) {
  return (
    <div className="card p-4">
      <p className="text-xs font-semibold uppercase tracking-wider text-ink-600">{label}</p>
      <p className={`mt-1 font-serif text-4xl font-semibold ${tone === "warn" && value > 0 ? "text-warn" : tone === "ok" ? "text-ok" : ""}`}>{value}</p>
    </div>
  );
}

export default function Dashboard() {
  const { user } = useAuth();
  const [data, setData] = useState<Data | null>(null);
  useEffect(() => { api.get<Data>("/dashboard").then(setData); }, []);
  if (!user) return null;
  if (!data) return <Spinner />;
  const t = data.totals;
  const scope = user.role === "chief" ? "Everything in the institution" : user.role === "hod" ? `${user.department} department` : "Your subjects";
  return (
    <>
      <PageHeader eyebrow={`${roleLabel[user.role]} · ${scope}`} title={`Welcome, ${user.name.split(" (")[0]}`} />
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        <Tile label="Exams" value={t.exams} />
        <Tile label="Awaiting rubric approval" value={t.awaiting_rubric} tone="warn" />
        <Tile label="Answer sheets" value={t.sheets} />
        <Tile label="Needs attention" value={t.needs_attention} tone="warn" />
        <Tile label="Flagged questions" value={t.flagged_questions} tone="warn" />
        <Tile label="Ready to verify" value={t.ready_to_verify} />
        <Tile label="Processing" value={t.processing} />
        <Tile label="Finalized" value={t.finalized} tone="ok" />
      </div>

      {user.role !== "teacher" && data.departments.length > 0 && (
        <section className="mt-8">
          <h2 className="mb-3 text-2xl font-semibold">By department</h2>
          <div className="card overflow-x-auto">
            <table className="w-full">
              <thead className="border-b border-cream-300"><tr><th className="th">Department</th><th className="th">Exams</th><th className="th">Sheets</th><th className="th">Finalized</th><th className="th">Needs attention</th></tr></thead>
              <tbody className="divide-y divide-cream-200">
                {data.departments.map((d) => (
                  <tr key={d.department}><td className="td font-semibold">{d.department}</td><td className="td">{d.exams}</td><td className="td">{d.sheets}</td><td className="td">{d.finalized}</td><td className="td">{d.needs_attention}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="mt-8">
        <div className="mb-3 flex items-end justify-between"><h2 className="text-2xl font-semibold">Recent exams</h2><Link to="/exams" className="text-sm font-semibold text-gold-700 underline">All exams</Link></div>
        {data.recent_exams.length === 0 ? (
          <Empty title="No exams yet">{user.role === "chief" ? "Exams appear here once teachers and HODs create them." : "Create your first exam to upload a question paper and syllabus."}</Empty>
        ) : (
          <ul className="space-y-2">
            {data.recent_exams.map((e) => (
              <li key={e.id}>
                <Link to={`/exams/${e.id}`} className="card flex flex-wrap items-center justify-between gap-2 p-4 hover:bg-cream-100">
                  <div><p className="font-semibold">{e.title}</p><p className="text-sm text-ink-600">{e.subject} · {e.program} · {e.department}</p></div>
                  <div className="flex items-center gap-3 text-sm text-ink-600"><span>{e.sheet_count} sheets</span>{EXAM_STATUS(e.status)}</div>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
