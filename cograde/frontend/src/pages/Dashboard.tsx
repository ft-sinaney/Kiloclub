import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { roleTitle, useAuth } from "../auth";
import { Badge, EXAM_STATUS, Empty, PageHeader, Spinner } from "../components/ui";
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
  const isChairman = user.role === "chairman";
  const waiting = user.role === "teacher" && (user.assignments ?? []).length === 0;
  return (
    <>
      <PageHeader eyebrow={`${roleTitle(user)} · ${user.staff_id}`} title={`Welcome, ${user.name.split(" (")[0]}`} />
      {waiting && <Empty title="You have not been assigned yet">The chairperson chooses chiefs and additionals for each paper. Once you are assigned, your papers will appear here.</Empty>}
      {t && !waiting && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
          <Tile label="Exams" value={t.exams} />
          <Tile label="Rubric not approved" value={t.awaiting_rubric} tone="warn" />
          <Tile label="Answer sheets" value={t.sheets} />
          <Tile label="Needs attention" value={t.needs_attention} tone="warn" />
          <Tile label="Ready to verify" value={t.ready_to_verify} />
          <Tile label="Finalized" value={t.finalized} tone="ok" />
          {user.role !== "teacher" || (user.assignments ?? []).some((a) => a.camp_role === "chief") ? (
            <>
              <Tile label="Awaiting chief recheck" value={t.awaiting_recheck} tone="warn" />
              <Tile label="Rechecked" value={t.rechecked} tone="ok" />
            </>
          ) : <Tile label="Flagged questions" value={t.flagged_questions} tone="warn" />}
        </div>
      )}

      {data.exams.length > 0 && (
        <section className="mt-8">
          <div className="mb-3 flex items-end justify-between"><h2 className="text-2xl font-semibold">{isChairman ? "All papers" : "Your papers"}</h2><Link to="/exams" className="text-sm font-semibold text-gold-700 underline">All exams</Link></div>
          <div className="card overflow-x-auto">
            <table className="w-full min-w-[620px]">
              <thead className="border-b border-cream-300"><tr><th className="th">Exam</th><th className="th">Subject</th>{!isChairman && <th className="th">Your role</th>}<th className="th">Status</th><th className="th">Sheets</th><th className="th">Finalized</th><th className="th">Rechecked</th></tr></thead>
              <tbody className="divide-y divide-cream-200">
                {data.exams.map((e) => (
                  <tr key={e.id} className="hover:bg-cream-100">
                    <td className="td"><Link className="font-semibold underline decoration-gold/60 underline-offset-2" to={`/exams/${e.id}`}>{e.title}</Link></td>
                    <td className="td">{e.subject} <span className="text-ink-600">· {e.program}</span></td>
                    {!isChairman && <td className="td">{e.my_role ? <Badge tone="gold">{e.my_role === "chief" ? "Chief" : "Additional"}</Badge> : "–"}</td>}
                    <td className="td">{EXAM_STATUS(e.status)}</td>
                    <td className="td">{e.sheets}</td><td className="td">{e.finalized}</td><td className="td">{e.rechecked}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {!waiting && data.exams.length === 0 && (
        <div className="mt-8"><Empty title="No exams yet">{isChairman ? "Create the first question paper under Exams, after assigning a chief under Team." : "Exams for your papers will appear here."}</Empty></div>
      )}
    </>
  );
}
