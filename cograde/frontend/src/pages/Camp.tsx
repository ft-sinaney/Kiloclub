import { useCallback, useEffect, useState } from "react";
import { ApiError, api } from "../api";
import { Badge, Empty, Modal, PageHeader, Spinner, useToast } from "../components/ui";
import type { CampOverview, CampPerson } from "../types";

/**
 * Chairperson: allocate the teachers. Chiefs first (each gets a unique code), then the rest as additionals,
 * each placed under a chief. A chief with their additionals and exams is a bubble.
 */
export default function Camp() {
  const toast = useToast();
  const [ov, setOv] = useState<CampOverview | null>(null);
  const [pickFor, setPickFor] = useState<CampPerson | null>(null);
  const load = useCallback(() => { api.get<CampOverview>("/camp/overview").then(setOv); }, []);
  useEffect(() => { load(); }, [load]);

  async function run(fn: () => Promise<CampOverview>, ok: string) {
    try { setOv(await fn()); toast(ok); } catch (err) { toast(err instanceof ApiError ? err.message : "Failed", "bad"); }
  }
  const makeChief = (u: CampPerson) => run(() => api.post<CampOverview>("/camp/chiefs", { user_id: u.user_id }), `${u.name} is now a chief`);
  const makeAdditional = (u: CampPerson, chief: number) => { setPickFor(null); return run(() => api.post<CampOverview>("/camp/additionals", { user_id: u.user_id, chief_id: chief }), `${u.name} allocated as an additional`); };
  const move = (u: CampPerson, chief: number) => run(() => api.patch<CampOverview>(`/camp/additionals/${u.user_id}`, { chief_id: chief }), `${u.name} moved`);
  const remove = (u: CampPerson) => run(() => api.del<CampOverview>(`/camp/members/${u.user_id}`), `${u.name} is back in the pool`);

  if (!ov) return <><PageHeader eyebrow="Chairperson" title="Team" /><Spinner /></>;
  const total = ov.unallocated.length + ov.chiefs.reduce((n, c) => n + 1 + c.additionals.length, 0);

  return (
    <>
      <PageHeader eyebrow="Chairperson" title="Team" />
      <p className="mb-6 max-w-2xl text-sm text-ink-600"><strong>Step 1:</strong> make some of the teachers chiefs. Each gets a unique code. <strong>Step 2:</strong> allocate the remaining teachers as additionals, choosing which chief each one works under. A chief, their additionals and their exams form a bubble that shares the question paper, answer key and rubric.</p>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <section aria-label="Chiefs and their additionals" className="space-y-4">
          <h2 className="text-2xl font-semibold">Chiefs <span className="font-sans text-sm font-normal text-ink-600">({ov.chiefs.length})</span></h2>
          {ov.chiefs.length === 0 && <Empty title="No chiefs yet">Start by making a teacher a chief, from the list on the right.</Empty>}
          {ov.chiefs.map((c) => (
            <article key={c.user_id} className="card p-4" aria-label={`${c.chief_code} ${c.name}`}>
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <p className="text-lg font-semibold"><Badge tone="gold">{c.chief_code}</Badge> {c.name}</p>
                  <p className="text-xs text-ink-600">{c.staff_id}{c.department && ` · ${c.department}`}</p>
                </div>
                <button className="btn-danger btn-sm" aria-label={`Remove chief ${c.name}`} onClick={() => remove(c)}>Remove</button>
              </div>
              <p className="mt-2 text-xs text-ink-600">{c.exams.length === 0 ? "No exams yet." : <>Exams: {c.exams.map((e) => `${e.paper_number} ${e.title}`).join(" · ")}</>}</p>
              <ul className="mt-2 divide-y divide-cream-200 rounded-md border border-cream-200 bg-white px-3 text-sm">
                {c.additionals.length === 0 && <li className="py-2 text-xs text-ink-600">No additionals under this chief yet.</li>}
                {c.additionals.map((a) => (
                  <li key={a.user_id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                    <span>{a.name} <span className="text-xs text-ink-600">· {a.staff_id}{a.sheets > 0 && ` · ${a.sheets} sheet${a.sheets === 1 ? "" : "s"}`}</span></span>
                    <span className="flex items-center gap-1.5">
                      {ov.chiefs.length > 1 && (
                        <select aria-label={`Move ${a.name} to another chief`} className="field w-auto py-1 text-xs" value={c.user_id} disabled={a.sheets > 0}
                          title={a.sheets > 0 ? "Already valuated sheets, so they stay with this chief" : undefined} onChange={(e) => move(a, Number(e.target.value))}>
                          {ov.chiefs.map((o) => <option key={o.user_id} value={o.user_id}>Under {o.chief_code}</option>)}
                        </select>
                      )}
                      <button className="btn-danger btn-sm" aria-label={`Remove ${a.name}`} disabled={a.sheets > 0} onClick={() => remove(a)}>Remove</button>
                    </span>
                  </li>
                ))}
              </ul>
            </article>
          ))}
        </section>

        <aside aria-label="Teachers not allocated" className="card h-fit p-4 xl:sticky xl:top-4">
          <h2 className="text-2xl font-semibold">Not allocated <span className="font-sans text-sm font-normal text-ink-600">({ov.unallocated.length} of {total})</span></h2>
          {ov.chairman && <p className="mt-1 text-xs text-ink-600">Chairperson: {ov.chairman.name} ({ov.chairman.staff_id}), who is not in this list.</p>}
          <ul className="mt-2 divide-y divide-cream-200 text-sm">
            {ov.unallocated.map((u) => (
              <li key={u.user_id} className="py-2.5">
                <p className="font-semibold">{u.name} <span className="font-normal text-ink-600">· {u.staff_id}</span></p>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  <button className="btn-primary btn-sm" onClick={() => makeChief(u)}>Make chief</button>
                  <button className="btn-ghost btn-sm" disabled={ov.chiefs.length === 0} title={ov.chiefs.length === 0 ? "Allocate a chief first" : undefined} onClick={() => setPickFor(u)}>Make additional</button>
                </div>
              </li>
            ))}
            {ov.unallocated.length === 0 && <li className="py-2 text-ink-600">Everyone is allocated.</li>}
          </ul>
        </aside>
      </div>

      {pickFor && (
        <Modal title={`Which chief will ${pickFor.name} work under?`} onClose={() => setPickFor(null)}>
          <ul className="mt-3 space-y-2">
            {ov.chiefs.map((c) => (
              <li key={c.user_id}>
                <button className="btn-ghost w-full justify-between text-left" onClick={() => makeAdditional(pickFor, c.user_id)}>
                  <span><strong>{c.chief_code}</strong> · {c.name}</span>
                  <span className="text-xs font-normal text-ink-600">{c.additionals.length} additional{c.additionals.length === 1 ? "" : "s"}</span>
                </button>
              </li>
            ))}
          </ul>
          <button className="btn-ghost mt-4" onClick={() => setPickFor(null)}>Cancel</button>
        </Modal>
      )}
    </>
  );
}
