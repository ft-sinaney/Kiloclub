import { useCallback, useEffect, useState } from "react";
import { ApiError, api } from "../api";
import { Badge, Empty, PageHeader, Spinner, useToast } from "../components/ui";
import type { CampPaper, CampPerson, PoolTeacher } from "../types";

/** Chairperson: choose each paper's chief and additionals from ALL teachers, and place additionals under a chief. */
export default function Camp() {
  const toast = useToast();
  const [papers, setPapers] = useState<CampPaper[] | null>(null);
  const [pool, setPool] = useState<PoolTeacher[]>([]);
  const load = useCallback(() => {
    api.get<CampPaper[]>("/camp/overview").then(setPapers);
    api.get<PoolTeacher[]>("/camp/teachers").then(setPool);
  }, []);
  useEffect(() => { load(); }, [load]);

  async function run(fn: () => Promise<unknown>, ok: string) {
    try { await fn(); toast(ok); load(); } catch (err) { toast(err instanceof ApiError ? err.message : "Failed", "bad"); }
  }
  const assign = (subject_id: number, user_id: number, camp_role: string, chief_id: number | null = null) =>
    run(() => api.post("/camp/assignments", { subject_id, user_id, camp_role, chief_id }), camp_role === "chief" ? "Chief assigned" : "Additional assigned");

  return (
    <>
      <PageHeader eyebrow="Chairperson" title="Team" />
      <p className="mb-6 max-w-2xl text-sm text-ink-600">For each paper, choose a <strong>chief</strong> (prepares the question paper and rubric, rechecks sheets) and the <strong>additionals</strong> under them (valuate the answer sheets). Anyone in the teacher pool can be chosen, whatever their department. Add teachers to the pool in <strong>Setup</strong>.</p>
      {!papers ? <Spinner /> : papers.length === 0 ? <Empty title="No subjects yet">Create classes and subjects in Setup first.</Empty> : (
        <div className="grid gap-5 xl:grid-cols-[minmax(0,3fr)_minmax(0,1fr)]">
          <div className="space-y-5">
            {papers.map((p) => <PaperCard key={p.subject_id} paper={p} pool={pool} onAssign={assign}
              onMove={(a, chief) => run(() => api.patch(`/camp/assignments/${a}`, { chief_id: chief }), "Moved")}
              onRemove={(a) => run(() => api.del(`/camp/assignments/${a}`), "Removed from the team")} />)}
          </div>
          <aside className="card h-fit p-4 xl:sticky xl:top-4">
            <h2 className="text-xl font-semibold">Teacher pool <span className="font-sans text-sm font-normal text-ink-600">({pool.length})</span></h2>
            <ul className="mt-2 divide-y divide-cream-200 text-sm">
              {pool.map((t) => (
                <li key={t.id} className="py-2">
                  <p className="font-semibold">{t.name} <span className="font-normal text-ink-600">· {t.staff_id}</span></p>
                  {t.assignments.length === 0 ? <p className="text-xs text-ink-600">Not assigned yet</p> : (
                    <p className="text-xs text-ink-600">{t.assignments.map((a) => `${a.camp_role === "chief" ? "Chief" : "Additional"} · ${a.subject}`).join(" | ")}</p>
                  )}
                </li>
              ))}
              {pool.length === 0 && <li className="py-2 text-ink-600">No teachers yet. Add some in Setup.</li>}
            </ul>
          </aside>
        </div>
      )}
    </>
  );
}

function PaperCard({ paper, pool, onAssign, onMove, onRemove }: {
  paper: CampPaper; pool: PoolTeacher[];
  onAssign: (subject: number, user: number, role: string, chief?: number | null) => void;
  onMove: (assignment: number, chief: number | null) => void; onRemove: (assignment: number) => void;
}) {
  const onTeam = new Set([...paper.chiefs.flatMap((c) => [c.user_id, ...c.additionals.map((a) => a.user_id)]), ...paper.unplaced_additionals.map((a) => a.user_id)]);
  const free = pool.filter((t) => !onTeam.has(t.id));
  const [chiefPick, setChiefPick] = useState("");
  const [addPick, setAddPick] = useState("");
  const [addUnder, setAddUnder] = useState("");
  const person = (a: CampPerson, chiefs: number | null) => (
    <li key={a.assignment_id} className="flex flex-wrap items-center justify-between gap-2 py-1.5">
      <span>{a.name} <span className="text-xs text-ink-600">· {a.staff_id}{a.sheets > 0 && ` · ${a.sheets} sheet${a.sheets === 1 ? "" : "s"}`}</span></span>
      <span className="flex items-center gap-1.5">
        {paper.chiefs.length > 0 && (
          <select aria-label={`Move ${a.name} to a chief`} className="field w-auto py-1 text-xs" value={chiefs ?? ""} onChange={(e) => onMove(a.assignment_id, e.target.value ? Number(e.target.value) : null)}>
            <option value="">No chief</option>{paper.chiefs.map((c) => <option key={c.user_id} value={c.user_id}>Under {c.name}</option>)}
          </select>
        )}
        <button className="btn-danger btn-sm" aria-label={`Remove ${a.name}`} onClick={() => onRemove(a.assignment_id)}>Remove</button>
      </span>
    </li>
  );
  return (
    <section className="card p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-2xl font-semibold">{paper.name}</h2>
        <p className="text-xs text-ink-600">{paper.code || "no code"} · {paper.program} · Sem {paper.semester} · {paper.exams} exam{paper.exams === 1 ? "" : "s"}</p>
      </div>
      {paper.chiefs.length === 0 && <p className="mt-2 rounded-md border border-warn/40 bg-warn/10 px-3 py-1.5 text-xs text-warn">No chief yet, so nobody can upload this paper's question paper.</p>}
      <div className="mt-3 space-y-3">
        {paper.chiefs.map((c) => (
          <div key={c.assignment_id} className="rounded-md border border-cream-200 bg-white p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-semibold"><Badge tone="gold">Chief</Badge> {c.name} <span className="text-xs font-normal text-ink-600">· {c.staff_id}</span></p>
              <button className="btn-danger btn-sm" aria-label={`Remove chief ${c.name}`} onClick={() => onRemove(c.assignment_id)}>Remove</button>
            </div>
            <ul className="mt-1 divide-y divide-cream-200 pl-4 text-sm">
              {c.additionals.length === 0 && <li className="py-1.5 text-xs text-ink-600">No additionals under this chief yet.</li>}
              {c.additionals.map((a) => person(a, c.user_id))}
            </ul>
          </div>
        ))}
        {paper.unplaced_additionals.length > 0 && (
          <div className="rounded-md border border-warn/40 bg-warn/5 p-3">
            <p className="text-sm font-semibold text-warn">Additionals not under a chief</p>
            <ul className="divide-y divide-cream-200 text-sm">{paper.unplaced_additionals.map((a) => person(a, null))}</ul>
          </div>
        )}
      </div>
      <div className="mt-3 grid gap-2 border-t border-cream-200 pt-3">
        <div className="flex flex-wrap gap-2">
          <select aria-label={`Choose a chief for ${paper.name}`} className="field min-w-[12rem] flex-1 py-1.5 text-sm" value={chiefPick} onChange={(e) => setChiefPick(e.target.value)}>
            <option value="">Add a chief…</option>{free.map((t) => <option key={t.id} value={t.id}>{t.name} · {t.staff_id}</option>)}
          </select>
          <button className="btn-primary btn-sm" disabled={!chiefPick} onClick={() => { onAssign(paper.subject_id, Number(chiefPick), "chief"); setChiefPick(""); }}>Add</button>
        </div>
        <div className="flex flex-wrap gap-2">
          <select aria-label={`Choose an additional for ${paper.name}`} className="field min-w-[12rem] flex-1 py-1.5 text-sm" value={addPick} onChange={(e) => setAddPick(e.target.value)}>
            <option value="">Add an additional…</option>{free.map((t) => <option key={t.id} value={t.id}>{t.name} · {t.staff_id}</option>)}
          </select>
          {paper.chiefs.length > 0 && (
            <select aria-label="Under which chief" className="field w-auto min-w-[10rem] py-1.5 text-sm" value={addUnder} onChange={(e) => setAddUnder(e.target.value)}>
              <option value="">No chief</option>{paper.chiefs.map((c) => <option key={c.user_id} value={c.user_id}>Under {c.name}</option>)}
            </select>
          )}
          <button className="btn-primary btn-sm" disabled={!addPick} onClick={() => { onAssign(paper.subject_id, Number(addPick), "additional", addUnder ? Number(addUnder) : null); setAddPick(""); }}>Add</button>
        </div>
      </div>
    </section>
  );
}
