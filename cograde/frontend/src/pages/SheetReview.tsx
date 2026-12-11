import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, api } from "../api";
import { AnswerBadge, Badge, ErrorNote, Notice, SheetBadge, Spinner, fmt, fmtCost, fmtTokens, useBlobUrl, useToast } from "../components/ui";
import type { Answer, SheetDetail } from "../types";

/** Show the transcript with uncertain / unreadable parts highlighted so the teacher knows where to look. */
function Marked({ text }: { text: string }) {
  const parts = text.split(/(\[\?[^\]]*?\?\]|\[\s*illegible[^\]]*\]|\[\s*diagram\b[^\]]*\])/gi);
  return (
    <p className="whitespace-pre-wrap rounded-md bg-white px-3 py-2 text-sm leading-relaxed">
      {parts.map((p, i) =>
        /^\[\?/.test(p) ? <mark key={i} className="rounded bg-gold/30 px-0.5" title="Read with low certainty">{p.slice(2, -2)}</mark>
        : /^\[\s*illegible/i.test(p) ? <mark key={i} className="rounded bg-bad/20 px-1 text-bad" title="Unreadable">unreadable</mark>
        : /^\[\s*diagram/i.test(p) ? <DrawingNote key={i} note={p} />
        : <span key={i}>{p}</span>)}
      {!text.trim() && <span className="text-ink-600">No text detected.</span>}
    </p>
  );
}

/** A drawing in the answer. The words after the colon are the reader's guess at what it shows, never part of the marking. */
function DrawingNote({ note }: { note: string }) {
  const what = note.replace(/^\[\s*diagram\s*:?\s*/i, "").replace(/\]$/, "").trim();
  return (
    <span className="mx-1 inline-block rounded border border-ink-600/30 bg-cream-100 px-2 py-0.5 align-middle text-xs text-ink-700" title="The AI does not mark drawings. Look at the scan.">
      <strong>Drawing</strong>{what && <span className="italic"> · reader's note: {what} (may be wrong)</span>}
    </span>
  );
}

function PageViewer({ sheet }: { sheet: SheetDetail }) {
  const [n, setN] = useState(1);
  const [processed, setProcessed] = useState(false);
  const { url, failed } = useBlobUrl(sheet.page_count ? `/sheets/${sheet.id}/pages/${n}?processed=${processed}` : null);
  const q = sheet.page_quality.find((p) => p.page === n);
  const drawings = q?.drawings ?? [];
  if (!sheet.page_count) return <Notice>No scanned pages. This sheet was typed in.</Notice>;
  return (
    <div className="card p-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1">
          <button className="btn-ghost btn-sm" disabled={n <= 1} onClick={() => setN(n - 1)} aria-label="Previous page">←</button>
          <span className="px-2 text-sm">Page {n} / {sheet.page_count}</span>
          <button className="btn-ghost btn-sm" disabled={n >= sheet.page_count} onClick={() => setN(n + 1)} aria-label="Next page">→</button>
        </div>
        <label className="flex items-center gap-1.5 text-xs"><input type="checkbox" checked={processed} onChange={(e) => setProcessed(e.target.checked)} /> Cleaned scan</label>
      </div>
      <div className="max-h-[75vh] overflow-auto rounded border border-cream-200 bg-white">
        {failed ? <p className="p-6 text-sm text-bad">Could not load this page.</p> : url ? (
          <div className="relative">
            <img src={url} alt={`Answer sheet page ${n}`} className="block w-full" />
            {processed && drawings.map(([x0, y0, x1, y1], i) => (
              <div key={i} className="pointer-events-none absolute rounded border-2 border-dashed border-warn bg-warn/10" aria-label="Drawing found here"
                style={{ left: `${x0 * 100}%`, top: `${y0 * 100}%`, width: `${(x1 - x0) * 100}%`, height: `${(y1 - y0) * 100}%` }}>
                <span className="absolute -top-5 left-0 rounded-t bg-warn px-1.5 text-[11px] font-semibold leading-5 text-white">Drawing: you mark this</span>
              </div>
            ))}
          </div>
        ) : <Spinner />}
      </div>
      {drawings.length > 0 && (
        <p className="mt-2 rounded border border-warn/40 bg-warn/10 px-2 py-1 text-xs">
          {drawings.length === 1 ? "A drawing was found" : `${drawings.length} drawings were found`} on this page. The AI does not mark drawings.
          {processed ? " They are outlined above." : <> <button className="underline" onClick={() => setProcessed(true)}>Show the cleaned scan</button> to see where.</>}
        </p>
      )}
      {q && (
        <p className="mt-2 text-xs text-ink-600">
          Scan quality {Math.round(q.score * 100)}%{q.issues.length > 0 && <span className="text-warn"> · {q.issues.join(", ")}</span>}
        </p>
      )}
    </div>
  );
}

/** The chief's recheck: change an examiner's verified marks. A note is required and the original marks are kept. */
function RecheckForm({ a, locked, onChanged }: { a: Answer; locked: boolean; onChanged: () => void }) {
  const toast = useToast();
  const [marks, setMarks] = useState(String(a.final_marks ?? ""));
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { setMarks(String(a.final_marks ?? "")); setNote(""); }, [a]);
  if (a.status !== "verified" || locked) return null;   // unverified answers are edited directly; approved sheets are locked
  const n = Number(marks);
  const ok = marks.trim() !== "" && !Number.isNaN(n) && n >= 0 && n <= a.max_marks && n !== a.final_marks && note.trim().length >= 3;
  async function save() {
    setBusy(true); setError("");
    try { await api.post(`/answers/${a.id}/recheck`, { marks: n, note }); toast(`Q${a.question_number} marks changed`); onChanged(); }
    catch (err) { setError(err instanceof ApiError ? err.message : "Could not save"); } finally { setBusy(false); }
  }
  return (
    <div className="mt-4 flex flex-wrap items-end gap-3 border-t border-cream-200 pt-3">
      <div>
        <label className="label" htmlFor={`rm${a.id}`}>Change marks (max {fmt(a.max_marks)})</label>
        <input id={`rm${a.id}`} inputMode="decimal" className="field w-28" value={marks} onChange={(e) => setMarks(e.target.value)} />
      </div>
      <div className="min-w-[12rem] flex-1">
        <label className="label" htmlFor={`rn${a.id}`}>Reason (required to change marks)</label>
        <input id={`rn${a.id}`} className="field" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Why the marks change" />
      </div>
      <button className="btn-primary btn-sm" disabled={busy || !ok} onClick={save}>Save recheck</button>
      {error && <div className="w-full"><ErrorNote error={error} /></div>}
    </div>
  );
}

function AnswerCard({ a, mode, locked, rubricVersion, onChanged }: { a: Answer; mode: "edit" | "chief" | "view"; locked: boolean; rubricVersion: number; onChanged: () => void }) {
  // The examiner edits their own sheet. The chief edits anything not yet verified, and rechecks verified marks.
  const readOnly = !(mode === "edit" || (mode === "chief" && a.status !== "verified" && !locked));
  const toast = useToast();
  const [text, setText] = useState(a.transcript);
  // A suggestion that leaves out a drawing is not a total, so the box starts empty and the examiner types the whole mark.
  const suggested = (x: Answer) => (x.ai_breakdown.some((b) => b.needs_teacher) ? "" : String(x.ai_marks ?? ""));
  const [marks, setMarks] = useState(String(a.final_marks ?? suggested(a)));
  const [note, setNote] = useState(a.teacher_note);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { setText(a.transcript); setMarks(String(a.final_marks ?? suggested(a))); setNote(a.teacher_note); }, [a]);

  const verified = a.status === "verified";
  const review = a.status === "ai_scored" && a.flag_reasons.length > 0;
  const textChanged = text !== a.transcript;
  const stale = a.graded_rubric_version !== null && a.graded_rubric_version !== rubricVersion;

  async function act(body: Record<string, unknown>, ok: string) {
    setBusy(true); setError("");
    try { await api.patch(`/answers/${a.id}`, body); toast(ok); onChanged(); }
    catch (err) { setError(err instanceof ApiError ? err.message : "Could not save"); } finally { setBusy(false); }
  }
  const n = Number(marks);
  const marksOk = marks.trim() !== "" && !Number.isNaN(n) && n >= 0 && n <= a.max_marks;

  return (
    <article className={`card p-4 ${a.status === "flagged" ? "border-warn/60" : ""}`} aria-label={`Question ${a.question_number}`}>
      <header className="flex flex-wrap items-start justify-between gap-2">
        <h3 className="text-xl font-semibold"><span className="text-gold-600">Q{a.question_number}</span> <span className="font-sans text-sm font-normal text-ink-600">{a.question_text}</span></h3>
        <div className="flex items-center gap-2"><AnswerBadge status={a.status} review={review} /><span className="text-sm font-semibold">{fmt(verified ? a.final_marks : a.ai_marks)} / {fmt(a.max_marks)}</span></div>
      </header>

      {a.flag_reasons.length > 0 && !verified && (
        <div className="mt-3 rounded-md border border-warn/40 bg-warn/10 px-3 py-2 text-sm">
          <p className="font-semibold text-warn">{a.status === "flagged" ? "The AI did not mark this question. It needs you:" : "Please double-check:"}</p>
          <ul className="list-disc pl-5">{a.flag_reasons.map((r) => <li key={r}>{r}</li>)}</ul>
        </div>
      )}
      {stale && !verified && <p className="mt-2 text-xs text-warn">Marked with an older version of the rubric. Re-evaluate the sheet to use the current one.</p>}

      <div className="mt-3">
        <label className="label" htmlFor={`t${a.id}`}>Student's answer {a.source === "handwriting" && a.ocr_confidence !== null && <span className="font-normal normal-case">· read with {Math.round(a.ocr_confidence * 100)}% confidence</span>}{a.source === "typed" && <span className="font-normal normal-case">· typed</span>}</label>
        {readOnly || verified ? <Marked text={a.transcript} /> : (
          <>
            <Marked text={text} />
            <textarea id={`t${a.id}`} rows={Math.min(8, Math.max(3, text.split("\n").length + 1))} className="field mt-2 font-mono text-xs" value={text} onChange={(e) => setText(e.target.value)} aria-label="Edit the answer text" />
            <p className="mt-1 text-xs text-ink-600">Fix any words the AI could not read against the scan, then re-mark. Highlighted words were read with low certainty.</p>
          </>
        )}
      </div>

      {a.ai_breakdown.length > 0 && (
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr className="border-b border-cream-300"><th className="th">Criterion</th><th className="th">Marks</th><th className="th">Why</th></tr></thead>
            <tbody className="divide-y divide-cream-200">
              {a.ai_breakdown.map((b) => (
                <tr key={b.id} className="align-top">
                  <td className="td font-medium">{b.label}</td>
                  <td className="td whitespace-nowrap">
                    {b.status === "teacher"
                      ? <Badge tone="warn">You mark · up to {fmt(b.max)}</Badge>
                      : <Badge tone={b.status === "full" ? "ok" : b.status === "partial" ? "gold" : "neutral"}>{fmt(b.awarded)} / {fmt(b.max)}</Badge>}
                  </td>
                  <td className="td text-ink-700">
                    {b.reasoning}
                    {b.evidence && <blockquote className={`mt-1 border-l-2 pl-2 text-xs italic ${b.evidence_verified ? "border-gold text-ink-600" : "border-bad text-bad"}`}>“{b.evidence}”{!b.evidence_verified && " (not found in the answer)"}</blockquote>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {a.ai_comment && <p className="mt-1 text-xs text-ink-600">{a.ai_comment}</p>}
        </div>
      )}

      {a.original_marks !== null && (
        <p className="mt-3 rounded-md border border-gold/40 bg-gold/10 px-3 py-2 text-sm">
          Changed by <strong>{a.rechecked_by}</strong>: the examiner gave <strong>{fmt(a.original_marks)}</strong>, now <strong>{fmt(a.final_marks)}</strong>.
          {a.recheck_note && <> “{a.recheck_note}”</>}
        </p>
      )}
      {mode === "chief" && <RecheckForm a={a} locked={locked} onChanged={onChanged} />}

      {!readOnly && (
        <div className="mt-4 flex flex-wrap items-end gap-3 border-t border-cream-200 pt-3">
          {verified ? (
            <button className="btn-ghost btn-sm" disabled={busy} onClick={() => act({ verify: false }, "Re-opened")}>Re-open</button>
          ) : (
            <>
              {textChanged && <button className="btn-gold btn-sm" disabled={busy} onClick={() => act({ transcript: text, regrade: true }, "Re-marked from your corrected text")}>Save text and re-mark</button>}
              <div>
                <label className="label" htmlFor={`m${a.id}`}>Final marks (max {fmt(a.max_marks)})</label>
                <input id={`m${a.id}`} inputMode="decimal" className="field w-28" value={marks} onChange={(e) => setMarks(e.target.value)} />
              </div>
              <div className="min-w-[10rem] flex-1">
                <label className="label" htmlFor={`n${a.id}`}>Note (optional)</label>
                <input id={`n${a.id}`} className="field" value={note} onChange={(e) => setNote(e.target.value)} />
              </div>
              <button className="btn-primary btn-sm" disabled={busy || !marksOk || textChanged} title={textChanged ? "Save the text change first" : undefined}
                onClick={() => act({ final_marks: n, teacher_note: note, verify: true }, `Q${a.question_number} verified`)}>
                {a.ai_marks !== null && n === a.ai_marks ? "Accept AI marks" : "Verify marks"}
              </button>
              {a.status === "flagged" && !a.attempted && <button className="btn-ghost btn-sm" disabled={busy} onClick={() => act({ final_marks: 0, verify: true, teacher_note: "Not attempted" }, "Marked as not attempted")}>Not attempted: award 0</button>}
            </>
          )}
        </div>
      )}
      {verified && a.teacher_note && <p className="mt-2 text-xs text-ink-600">Teacher note: {a.teacher_note}</p>}
      {error && <div className="mt-2"><ErrorNote error={error} /></div>}
    </article>
  );
}

export default function SheetReview() {
  const { sheetId } = useParams();
  const toast = useToast();
  const [sheet, setSheet] = useState<SheetDetail | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => api.get<SheetDetail>(`/sheets/${sheetId}`).then(setSheet).catch((e: ApiError) => setError(e.message)), [sheetId]);
  useEffect(() => { load(); }, [load]);
  const busy = sheet?.status === "queued" || sheet?.status === "evaluating";
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [busy, load]);

  if (error) return <ErrorNote error={error} />;
  if (!sheet) return <Spinner />;
  const clean = sheet.answers.filter((a) => a.status === "ai_scored" && a.flag_reasons.length === 0).length;

  async function acceptClean() {
    const r = await api.post<{ accepted: number }>(`/sheets/${sheet!.id}/accept-ai`);
    toast(`${r.accepted} question(s) verified`); load();
  }
  async function confirmRecheck() {
    const note = prompt("Optional note for this approval:") ?? "";
    try { await api.post(`/sheets/${sheet!.id}/recheck`, { note }); toast("Sheet approved. It is now locked."); load(); }
    catch (err) { toast(err instanceof ApiError ? err.message : "Could not approve", "bad"); }
  }
  async function reopenRecheck() {
    if (!confirm("Reopen this sheet? The examiner will be able to change it again.")) return;
    try { await api.del(`/sheets/${sheet!.id}/recheck`); toast("Sheet reopened"); load(); }
    catch (err) { toast(err instanceof ApiError ? err.message : "Could not reopen", "bad"); }
  }
  async function reEvaluate() {
    try { await api.post(`/sheets/${sheet!.id}/evaluate`); toast("Evaluating again. Verified questions are kept."); load(); }
    catch (err) { toast(err instanceof ApiError ? err.message : "Could not start", "bad"); }
  }

  return (
    <>
      <p className="mb-1 text-sm"><Link to={`/exams/${sheet.exam_id}`} className="text-gold-700 underline">← {sheet.exam.title}</Link></p>
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="eyebrow">{sheet.exam.paper_number} · {sheet.exam.subject} · {sheet.exam.program}</p>
          <h1 className="text-3xl font-semibold sm:text-4xl">{sheet.roll_no}{sheet.student_name && <span className="text-ink-600"> · {sheet.student_name}</span>}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
            <SheetBadge state={sheet.state} />
            {sheet.rechecked_at && <Badge tone="ok">Approved by {sheet.rechecked_by}</Badge>}
            <span>{sheet.state === "finalized" ? <strong>{fmt(sheet.final_total)}</strong> : <>{fmt(sheet.suggested_total)} <span className="text-ink-600">suggested</span></>} / {fmt(sheet.max_total)}</span>
            <span className="text-ink-600">· {sheet.verified}/{sheet.questions} verified{sheet.flagged > 0 && ` · ${sheet.flagged} need you`}</span>
            <span className="text-xs text-ink-600">· Examiner {sheet.valuer.name} ({sheet.valuer.staff_id})</span>
            {sheet.engine && <span className="text-xs text-ink-600">· {sheet.engine}</span>}
            {sheet.usage && <span className="text-xs text-ink-600" title={`${sheet.usage.calls} AI requests`}>· AI used {fmtTokens(sheet.usage.input_tokens + sheet.usage.output_tokens)} tokens {fmtCost(sheet.usage.cost_usd)}</span>}
          </div>
        </div>
        {sheet.can_edit && (
          <div className="flex flex-wrap gap-2">
            <button className="btn-gold" disabled={clean === 0 || busy} onClick={acceptClean}>Accept {clean} clean AI mark{clean === 1 ? "" : "s"}</button>
            <button className="btn-ghost" disabled={busy} onClick={reEvaluate}>Re-evaluate</button>
          </div>
        )}
        {sheet.can_recheck && (
          <div className="flex flex-wrap gap-2">
            {sheet.rechecked_at
              ? <button className="btn-ghost" onClick={reopenRecheck}>Reopen sheet</button>
              : <button className="btn-gold" disabled={sheet.state !== "finalized"} title={sheet.state !== "finalized" ? "Every question must be verified first" : undefined} onClick={confirmRecheck}>Approve sheet</button>}
          </div>
        )}
      </div>

      {busy && <Spinner label="Evaluating this sheet" />}
      {sheet.status === "error" && <div className="mb-4"><ErrorNote error={`Evaluation failed: ${sheet.error}`} /></div>}
      {!sheet.can_edit && !sheet.can_recheck && <div className="mb-4"><Notice>View-only access.</Notice></div>}
      {sheet.rechecked_at && sheet.valuer && <div className="mb-4"><Notice tone="ok">Approved by {sheet.rechecked_by}, so this sheet is locked.{sheet.recheck_note && <> “{sheet.recheck_note}”</>}</Notice></div>}
      {sheet.can_recheck && !sheet.rechecked_at && <div className="mb-4"><Notice>You are reviewing {sheet.valuer.name}'s work. You can edit anything not yet verified, and change verified marks (a reason is required and their original is kept). Approving the sheet is optional; it locks it.</Notice></div>}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <div className="space-y-3 lg:sticky lg:top-4 lg:self-start">
          <PageViewer sheet={sheet} />
          {sheet.ocr_text && (
            <details className="card p-3 text-sm">
              <summary className="cursor-pointer font-semibold text-gold-700">Raw reading of the scan</summary>
              <p className="mt-1 text-xs text-ink-600">Exactly what the reader produced, before it was split into answers.</p>
              <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap rounded bg-white p-2 font-mono text-xs">{sheet.ocr_text}</pre>
            </details>
          )}
        </div>
        <div className="space-y-4">
          {sheet.answers.length === 0 && !busy && <Notice>No answers recorded yet.</Notice>}
          {sheet.answers.map((a) => <AnswerCard key={a.id} a={a} mode={sheet.can_edit ? "edit" : sheet.can_recheck ? "chief" : "view"} locked={!!sheet.rechecked_at} rubricVersion={sheet.exam.rubric_version} onChanged={load} />)}
        </div>
      </div>
    </>
  );
}
