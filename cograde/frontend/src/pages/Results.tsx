import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Badge, EXAM_STATUS, Empty, PageHeader, SheetBadge, Spinner, fmt, fmtCost, fmtTokens } from "../components/ui";
import type { ResultsOverview } from "../types";

const fmtDate = (d: string | null) => (d ? new Date(d + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "–");

/** Chairperson: every student's result, read-only, sectioned by department, then class, then exam. */
export default function Results() {
  const [tree, setTree] = useState<ResultsOverview[] | null>(null);
  useEffect(() => { api.get<ResultsOverview[]>("/overview/results").then(setTree); }, []);
  if (!tree) return <><PageHeader eyebrow="Chairperson" title="Results" /><Spinner /></>;
  const students = tree.reduce((n, d) => n + d.classes.reduce((m, c) => m + c.exams.reduce((k, e) => k + e.sheets.length, 0), 0), 0);
  return (
    <>
      <PageHeader eyebrow="Chairperson · read-only" title="Results" />
      <p className="mb-6 text-sm text-ink-600">{students} answer sheet{students === 1 ? "" : "s"} across the camp, grouped by department and class. Open a student to read the answers and marks.</p>
      {tree.length === 0 ? <Empty title="No departments yet">Set up departments and classes under Setup.</Empty> : (
        <div className="space-y-5">
          {tree.map((d) => (
            <details key={d.id} open className="card p-4">
              <summary className="cursor-pointer text-2xl font-semibold">{d.name}</summary>
              <div className="mt-3 space-y-4">
                {d.classes.length === 0 && <p className="text-sm text-ink-600">No classes yet.</p>}
                {d.classes.map((c) => (
                  <details key={c.id} open className="rounded-md border border-cream-200 bg-white p-3">
                    <summary className="cursor-pointer text-xl font-semibold">{c.name} <span className="font-sans text-sm font-normal text-ink-600">· {c.exams.length} exam{c.exams.length === 1 ? "" : "s"}</span></summary>
                    {c.exams.length === 0 && <p className="mt-2 text-sm text-ink-600">No exams yet.</p>}
                    <div className="mt-3 space-y-4">
                      {c.exams.map((e) => (
                        <section key={e.id} aria-label={e.title}>
                          <div className="flex flex-wrap items-baseline justify-between gap-2">
                            <p className="font-semibold"><Link className="underline decoration-gold/60 underline-offset-2" to={`/exams/${e.id}`}>{e.title}</Link> <span className="font-mono text-xs font-normal text-ink-600">{e.paper_number}</span></p>
                            <p className="flex flex-wrap items-center gap-2 text-xs text-ink-600">{e.subject} · Sem {e.semester} · {fmtDate(e.start_date)} to {fmtDate(e.end_date)} {e.chief && <Badge tone="gold">{e.chief.chief_code} · {e.chief.name}</Badge>} {EXAM_STATUS(e.status)} {e.ai.tokens > 0 && <span title="AI tokens and cost for this exam: question paper and rubric, plus valuation">AI {fmtTokens(e.ai.tokens)} tokens {fmtCost(e.ai.cost_usd)}</span>}</p>
                          </div>
                          {e.sheets.length === 0 ? <p className="mt-1 text-sm text-ink-600">No answer sheets yet.</p> : (
                            <div className="mt-2 overflow-x-auto rounded-md border border-cream-200">
                              <table className="w-full min-w-[560px]">
                                <thead className="border-b border-cream-300"><tr><th className="th">Roll no</th><th className="th">Student</th><th className="th">Examiner</th><th className="th">Marks</th><th className="th">Status</th></tr></thead>
                                <tbody className="divide-y divide-cream-200">
                                  {e.sheets.map((s) => (
                                    <tr key={s.sheet_id} className="hover:bg-cream-100">
                                      <td className="td"><Link className="font-semibold underline decoration-gold/60 underline-offset-2" to={`/sheets/${s.sheet_id}`}>{s.roll_no}</Link></td>
                                      <td className="td">{s.student_name || "–"}</td>
                                      <td className="td">{s.examiner.name} <span className="text-xs text-ink-600">· {s.examiner.staff_id}</span></td>
                                      <td className="td">{s.is_final ? <strong>{fmt(s.total)}</strong> : <span className="text-ink-600" title="AI suggestion, not yet verified">({fmt(s.total)})</span>} / {fmt(s.max_total)}</td>
                                      <td className="td"><SheetBadge state={s.state} />{s.approved_by && <> <Badge tone="ok">Approved by {s.approved_by}</Badge></>}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          )}
                        </section>
                      ))}
                    </div>
                  </details>
                ))}
              </div>
            </details>
          ))}
        </div>
      )}
      <p className="mt-4 text-xs text-ink-600">Marks in brackets are AI suggestions that have not been verified yet.</p>
    </>
  );
}
