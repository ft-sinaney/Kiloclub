import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApiError, api, download } from "../api";
import { Badge, EXAM_STATUS, Empty, ErrorNote, Notice, PageHeader, SheetBadge, Spinner, fmt, fmtCost, fmtTokens, useToast } from "../components/ui";
import type { Exam, Question, ResultsData, SheetSummary } from "../types";

type Tab = "papers" | "rubric" | "sheets" | "results";
const fmtDay = (d: string | null) => (d ? new Date(d + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "–");

// ---------------------------------------------------------------------------------------------
export default function ExamDetail() {
  const { examId } = useParams();
  const [exam, setExam] = useState<Exam | null>(null);
  const [tab, setTab] = useState<Tab>("papers");
  const [error, setError] = useState("");

  const load = useCallback(() => api.get<Exam>(`/exams/${examId}`).then(setExam).catch((e: ApiError) => setError(e.message)), [examId]);
  useEffect(() => { load(); }, [load]);

  // open on the step that needs the teacher's attention
  const [picked, setPicked] = useState(false);
  useEffect(() => {
    if (!exam || picked) return;
    setPicked(true);
    if (exam.status === "rubric_approved") setTab("sheets");
    else if (exam.questions.length > 0 && exam.can_prepare) setTab("rubric");
    else if (exam.questions.length > 0) setTab("papers");
  }, [exam, picked]);

  if (error) return <ErrorNote error={error} />;
  if (!exam) return <Spinner />;

  const approved = exam.status === "rubric_approved";
  const steps: { id: Tab; n: number; label: string; done: boolean; locked?: boolean }[] = [
    { id: "papers", n: 1, label: "Papers & questions", done: exam.questions.length > 0 },
    { id: "rubric", n: 2, label: "Rubric", done: approved },
    { id: "sheets", n: 3, label: "Answer sheets", done: exam.sheet_count > 0, locked: !approved },
    { id: "results", n: 4, label: "Results", done: false, locked: !approved },
  ];

  return (
    <>
      <PageHeader eyebrow={`${exam.paper_number} · ${exam.subject} · ${exam.program}`} title={exam.title}>
        {exam.my_role && <Badge tone="gold">You are {exam.my_role === "chief" ? "the chief" : "an additional"}</Badge>}
        {exam.chief && <Badge tone="gold">{exam.chief.chief_code} · {exam.chief.name}</Badge>}
        <Badge>Sem {exam.semester}</Badge>
        {exam.start_date && <Badge>{fmtDay(exam.start_date)} to {fmtDay(exam.end_date)}</Badge>}
        {EXAM_STATUS(exam.status)}
        <Badge>{exam.total_marks} marks</Badge>
      </PageHeader>
      {exam.view_only && <div className="mb-4"><Notice>You have view-only access. You can read everything here but not change it.</Notice></div>}
      {exam.can_valuate && <div className="mb-4"><Notice>The chief prepares the question paper and rubric. You can read them here, and valuate your own answer sheets in step 3.</Notice></div>}
      {exam.can_prepare && exam.status !== "rubric_approved" && <div className="mb-4"><Notice>You are the chief of this paper: upload the question paper and syllabus, then generate and approve the rubric. Your additionals read it as soon as you approve.</Notice></div>}

      <nav aria-label="Exam steps" className="mb-6 grid grid-cols-2 gap-2 sm:grid-cols-4">
        {steps.map((s) => (
          <button key={s.id} onClick={() => setTab(s.id)} aria-current={tab === s.id ? "step" : undefined}
            className={`rounded-lg border px-3 py-2.5 text-left transition-colors ${tab === s.id ? "border-ink bg-ink text-cream" : "border-cream-300 bg-cream-50 hover:bg-cream-100"} ${s.locked ? "opacity-60" : ""}`}>
            <span className={`font-serif text-2xl font-semibold ${tab === s.id ? "text-gold-300" : "text-gold-600"}`}>{String(s.n).padStart(2, "0")}</span>
            <span className="ml-2 text-sm font-semibold">{s.label}</span>
            {s.done && <span className="ml-1 text-xs" aria-label="done">✓</span>}
          </button>
        ))}
      </nav>

      {tab === "papers" && <PapersTab exam={exam} readOnly={!exam.can_prepare} onChange={setExam} />}
      {tab === "rubric" && <RubricTab exam={exam} readOnly={!exam.can_prepare} onChange={setExam} />}
      {tab === "sheets" && <SheetsTab exam={exam} readOnly={!exam.can_valuate} onReload={load} />}
      {tab === "results" && <ResultsTab exam={exam} />}
    </>
  );
}

// ---- 1. papers & questions -------------------------------------------------------------------
interface QRow { number: string; text: string; marks: string }

function PapersTab({ exam, readOnly, onChange }: { exam: Exam; readOnly: boolean; onChange: (e: Exam) => void }) {
  const toast = useToast();
  const locked = exam.sheet_count > 0;
  const toRows = (qs: Question[]): QRow[] => qs.map((q) => ({ number: q.number, text: q.text, marks: String(q.max_marks) }));
  const [rows, setRows] = useState<QRow[]>(toRows(exam.questions));
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [qpFiles, setQpFiles] = useState<FileList | null>(null);
  const [sylFiles, setSylFiles] = useState<FileList | null>(null);
  const [qpText, setQpText] = useState("");
  const [sylText, setSylText] = useState("");
  useEffect(() => setRows(toRows(exam.questions)), [exam.questions]); // eslint-disable-line react-hooks/exhaustive-deps

  const dirty = JSON.stringify(rows) !== JSON.stringify(toRows(exam.questions));
  const total = rows.reduce((s, r) => s + (Number(r.marks) || 0), 0);

  async function saveQuestions() {
    setBusy(true); setError("");
    try {
      const e = await api.put<Exam>(`/exams/${exam.id}/questions`, { questions: rows.map((r) => ({ number: r.number.trim(), text: r.text, max_marks: Number(r.marks) || 0 })) });
      onChange(e); toast("Questions saved");
    } catch (err) { setError(err instanceof ApiError ? err.message : "Could not save"); } finally { setBusy(false); }
  }

  async function uploadPapers(e: FormEvent, reanalyse: boolean) {
    e.preventDefault(); setBusy(true); setError("");
    const fd = new FormData();
    fd.set("qp_text", qpText); fd.set("syllabus_text", sylText); fd.set("reanalyse", String(reanalyse));
    Array.from(qpFiles ?? []).forEach((f) => fd.append("qp_files", f));
    Array.from(sylFiles ?? []).forEach((f) => fd.append("syllabus_files", f));
    try {
      const res = await api.form<Exam>(`/exams/${exam.id}/papers`, fd);
      onChange(res); setQpFiles(null); setSylFiles(null); setQpText(""); setSylText("");
      toast(res.warning ? res.warning : "Papers updated", res.warning ? "bad" : "ok");
    } catch (err) { setError(err instanceof ApiError ? err.message : "Upload failed"); } finally { setBusy(false); }
  }

  return (
    <div className="space-y-6">
      <section className="card p-5">
        <h2 className="text-2xl font-semibold">Question paper & syllabus</h2>
        <div className="mt-3 flex flex-wrap gap-2 text-sm">
          <Badge tone={exam.has_question_paper ? "ok" : "warn"}>{exam.has_question_paper ? "Question paper uploaded" : "No question paper"}</Badge>
          <Badge tone={exam.has_syllabus ? "ok" : "warn"}>{exam.has_syllabus ? "Syllabus uploaded" : "No syllabus"}</Badge>
        </div>
        {readOnly && !exam.has_question_paper && <div className="mt-3"><Notice tone="warn">The chief has not uploaded the question paper yet.</Notice></div>}
        {!readOnly && (
          <form onSubmit={(e) => uploadPapers(e, false)} className="mt-4 space-y-3">
            <div className="grid gap-4 lg:grid-cols-2">
              <div>
                <label className="label" htmlFor="qpf">{exam.has_question_paper ? "Replace question paper" : "Question paper"} (PDF, image or text)</label>
                <input id="qpf" type="file" multiple accept=".pdf,.png,.jpg,.jpeg,.txt" disabled={locked} onChange={(e) => setQpFiles(e.target.files)} className="block w-full text-sm" />
                <textarea aria-label="Question paper text" rows={3} className="field mt-2 font-mono text-xs" disabled={locked} value={qpText} onChange={(e) => setQpText(e.target.value)} placeholder="…or paste the questions" />
              </div>
              <div>
                <label className="label" htmlFor="syf">{exam.has_syllabus ? "Replace syllabus" : "Syllabus"} (PDF, image or text)</label>
                <input id="syf" type="file" multiple accept=".pdf,.png,.jpg,.jpeg,.txt" onChange={(e) => setSylFiles(e.target.files)} className="block w-full text-sm" />
                <textarea aria-label="Syllabus text" rows={3} className="field mt-2 font-mono text-xs" value={sylText} onChange={(e) => setSylText(e.target.value)} placeholder="…or paste the syllabus" />
              </div>
            </div>
            {locked && <p className="text-xs text-ink-600">Answer sheets exist, so the question paper is locked. You can still replace the syllabus.</p>}
            <button className="btn-ghost" disabled={busy || (!qpFiles?.length && !sylFiles?.length && !qpText.trim() && !sylText.trim())}>Upload</button>
          </form>
        )}
      </section>

      <section className="card p-5">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div><h2 className="text-2xl font-semibold">Questions</h2><p className="text-sm text-ink-600">Read from the question paper. Check every number and mark value; the rubric is built from these.</p></div>
          {!readOnly && !locked && exam.has_question_paper && (
            <button className="btn-ghost btn-sm" disabled={busy} onClick={(e) => { if (confirm("Read the questions from the paper again? Your edits to the question list will be replaced.")) uploadPapers(e as unknown as FormEvent, true); }}>Re-read from paper</button>
          )}
        </div>
        {rows.length === 0 && !readOnly && <div className="mt-4"><Notice tone="warn">No questions yet. {exam.has_question_paper ? "The paper could not be read automatically; add the questions by hand below." : "Upload a question paper above or add them by hand."}</Notice></div>}
        <div className="mt-4 space-y-2">
          {rows.map((r, i) => (
            <div key={i} className="grid grid-cols-[4.5rem_1fr_5.5rem_auto] items-start gap-2">
              <input aria-label={`Question ${i + 1} number`} className="field" value={r.number} disabled={readOnly || locked} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, number: e.target.value } : x)))} />
              <textarea aria-label={`Question ${i + 1} text`} rows={2} className="field" value={r.text} disabled={readOnly || locked} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))} />
              <input aria-label={`Question ${i + 1} marks`} inputMode="decimal" className="field" value={r.marks} disabled={readOnly || locked} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, marks: e.target.value } : x)))} />
              {!readOnly && !locked && <button className="btn-danger btn-sm mt-1" aria-label={`Remove question ${i + 1}`} onClick={() => setRows(rows.filter((_, j) => j !== i))}>✕</button>}
            </div>
          ))}
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <span className="text-sm text-ink-600">Total: <strong className="text-ink">{total}</strong> marks</span>
          {!readOnly && !locked && (
            <>
              <button className="btn-ghost btn-sm" onClick={() => setRows([...rows, { number: String(rows.length + 1), text: "", marks: "" }])}>Add question</button>
              <button className="btn-primary btn-sm" disabled={busy || !dirty || rows.some((r) => !r.number.trim() || !r.text.trim())} onClick={saveQuestions}>Save questions</button>
            </>
          )}
          {locked && <span className="text-xs text-ink-600">Locked: answer sheets already exist.</span>}
        </div>
        {error && <div className="mt-3"><ErrorNote error={error} /></div>}
      </section>
    </div>
  );
}

// ---- 2. rubric -------------------------------------------------------------------------------
interface EditCrit { id?: string; label: string; description: string; marks: string; kw: string; concepts: string[]; visual?: boolean | null }

// Same wording the server uses to guess that a criterion is a drawing (ai/grading.py). A drawing is marked by a person, never by the AI.
const DRAWING_WORDS = /\b(diagrams?|draw|draws|drawn|drawing|drawings|sketch\w*|flow ?charts?|schematics?|illustrat\w+)\b/i;
const isDrawing = (c: EditCrit) => c.visual ?? DRAWING_WORDS.test(`${c.label} ${c.description}`);

function RubricTab({ exam, readOnly, onChange }: { exam: Exam; readOnly: boolean; onChange: (e: Exam) => void }) {
  const toast = useToast();
  const toEdit = useCallback(() => Object.fromEntries(exam.questions.map((q) => [q.number, q.rubric.map((c): EditCrit => ({ id: c.id, label: c.label, description: c.description, marks: String(c.marks), kw: c.keywords.join(", "), concepts: c.concepts, visual: c.visual ?? null }))])), [exam.questions]);
  const [edit, setEdit] = useState<Record<string, EditCrit[]>>(toEdit);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState<{ message: string; problems: string[] } | null>(null);
  useEffect(() => { setEdit(toEdit()); setDirty(false); }, [toEdit]);

  const hasRubric = exam.questions.some((q) => q.rubric.length > 0);
  const approved = exam.status === "rubric_approved";
  const payload = useMemo(() => ({ questions: exam.questions.map((q) => ({ number: q.number, criteria: (edit[q.number] ?? []).map((c) => ({ id: c.id ?? null, label: c.label, description: c.description, marks: Number(c.marks) || 0, concepts: c.concepts, keywords: c.kw.split(",").map((k) => k.trim()).filter(Boolean), visual: c.visual ?? null })) })) }), [edit, exam.questions]);

  async function run<T extends Exam>(name: string, fn: () => Promise<T>, ok: string) {
    setBusy(name); setError(null);
    try { const e = await fn(); onChange(e); setDirty(false); toast(ok); }
    catch (err) { setError(err instanceof ApiError ? { message: err.message, problems: err.problems } : { message: "Something went wrong", problems: [] }); }
    finally { setBusy(""); }
  }
  const generate = () => { if (!hasRubric || confirm("Replace the current rubric with a new AI-generated one?")) run("gen", () => api.post<Exam>(`/exams/${exam.id}/rubric/generate`), "Rubric generated. Review it, then approve."); };
  const save = () => run("save", () => api.put<Exam>(`/exams/${exam.id}/rubric`, payload), "Rubric saved. Approve it to start marking.");
  const approve = async () => {
    if (dirty) { try { await api.put<Exam>(`/exams/${exam.id}/rubric`, payload); } catch (err) { setError({ message: err instanceof ApiError ? err.message : "Could not save", problems: [] }); return; } }
    run("approve", () => api.post<Exam>(`/exams/${exam.id}/rubric/approve`), "Rubric approved. You can now upload answer sheets.");
  };
  const upload = (f: File | undefined) => {
    if (!f) return;
    const fd = new FormData(); fd.set("file", f);
    run("upload", () => api.form<Exam>(`/exams/${exam.id}/rubric/upload`, fd), "Rubric uploaded. Review it, then approve.");
  };
  const patch = (q: string, i: number, p: Partial<EditCrit>) => { setEdit({ ...edit, [q]: edit[q].map((c, j) => (j === i ? { ...c, ...p } : c)) }); setDirty(true); };

  if (exam.questions.length === 0) return <Empty title={readOnly ? "Waiting for the chief" : "Add the questions first"}>{readOnly ? "The rubric appears here once the chief has uploaded the question paper and built it." : "The rubric is built from the question paper and syllabus. Go to step 1."}</Empty>;

  return (
    <div className="space-y-5">
      {approved && !dirty ? (
        <Notice tone="ok"><strong>Rubric approved</strong> (version {exam.rubric_version}). Answer sheets are marked against exactly this rubric. Editing it will require approving again.</Notice>
      ) : hasRubric ? (
        <Notice tone="warn"><strong>Not approved yet.</strong> Check each criterion and its marks. No answer sheet can be uploaded or marked until a teacher approves the rubric.</Notice>
      ) : readOnly ? (
        <Notice tone="warn">The chief has not prepared the rubric yet.</Notice>
      ) : (
        <Notice>Generate a rubric from the question paper and syllabus, or upload your own. You approve it before any answer is marked.</Notice>
      )}

      {!readOnly && (
        <div className="flex flex-wrap items-center gap-2">
          <button className="btn-gold" onClick={generate} disabled={!!busy}>{busy === "gen" ? "Generating…" : hasRubric ? "Regenerate with AI" : "Generate rubric with AI"}</button>
          <label className={`btn-ghost cursor-pointer ${busy ? "pointer-events-none opacity-50" : ""}`}>
            {busy === "upload" ? "Uploading…" : "Upload my own rubric"}
            <input type="file" className="sr-only" accept=".json,.csv,.pdf,.png,.jpg,.jpeg,.txt" onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} />
          </label>
          <button className="btn-ghost btn-sm" onClick={() => download("/rubric/template.csv", "rubric-template.csv")}>CSV template</button>
          {hasRubric && (
            <>
              <button className="btn-ghost" onClick={save} disabled={!dirty || !!busy}>Save edits</button>
              <button className="btn-primary" onClick={approve} disabled={!!busy || (approved && !dirty)}>{busy === "approve" ? "Approving…" : "Approve rubric"}</button>
            </>
          )}
        </div>
      )}
      {error && <ErrorNote error={error.message} problems={error.problems} />}
      {!error && exam.rubric_problems.length > 0 && <ErrorNote error="Fix these before approving:" problems={exam.rubric_problems} />}
      {exam.rubric_source && <p className="text-xs text-ink-600">Source: {exam.rubric_source === "ai" ? "generated by AI from the question paper and syllabus" : exam.rubric_source === "upload" ? "uploaded by a teacher" : "edited by a teacher"}.</p>}

      {hasRubric && exam.questions.map((q) => {
        const crits = edit[q.number] ?? [];
        const sum = crits.reduce((s, c) => s + (Number(c.marks) || 0), 0);
        const ok = Math.abs(sum - q.max_marks) < 1e-9;
        return (
          <section key={q.id} className="card p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <h3 className="text-xl font-semibold"><span className="text-gold-600">Q{q.number}</span> <span className="font-sans text-sm font-normal text-ink-600">{q.text}</span></h3>
              <Badge tone={ok ? "ok" : "bad"}>{fmt(sum)} / {fmt(q.max_marks)} marks</Badge>
            </div>
            <div className="mt-3 space-y-2">
              {crits.map((c, i) => (
                <div key={i} className="grid gap-2 rounded-md border border-cream-200 bg-white p-3 sm:grid-cols-[1fr_5rem_auto]">
                  <div className="space-y-2">
                    <input aria-label="Criterion" className="field font-semibold" value={c.label} disabled={readOnly} onChange={(e) => patch(q.number, i, { label: e.target.value })} />
                    <textarea aria-label="What earns the marks" rows={2} className="field" value={c.description} disabled={readOnly} onChange={(e) => patch(q.number, i, { description: e.target.value, concepts: c.concepts.length <= 1 ? [e.target.value] : c.concepts })} />
                    <input aria-label="Keywords (hints only)" className="field text-xs" placeholder="Keyword hints, comma separated (not required in answers)" value={c.kw} disabled={readOnly} onChange={(e) => patch(q.number, i, { kw: e.target.value })} />
                    <label className="flex items-center gap-2 text-xs text-ink-700">
                      <input type="checkbox" checked={isDrawing(c)} disabled={readOnly} onChange={(e) => patch(q.number, i, { visual: e.target.checked })} />
                      A drawing: the examiner marks this, the AI does not
                    </label>
                  </div>
                  <input aria-label="Marks" inputMode="decimal" className="field h-fit" value={c.marks} disabled={readOnly} onChange={(e) => patch(q.number, i, { marks: e.target.value })} />
                  {!readOnly && <button className="btn-danger btn-sm h-fit" aria-label="Remove criterion" onClick={() => { setEdit({ ...edit, [q.number]: crits.filter((_, j) => j !== i) }); setDirty(true); }}>✕</button>}
                </div>
              ))}
            </div>
            {!readOnly && <button className="btn-ghost btn-sm mt-2" onClick={() => { setEdit({ ...edit, [q.number]: [...crits, { label: "", description: "", marks: "1", kw: "", concepts: [] }] }); setDirty(true); }}>Add criterion</button>}
          </section>
        );
      })}
    </div>
  );
}

// ---- 3. answer sheets ------------------------------------------------------------------------
function SheetsTab({ exam, readOnly, onReload }: { exam: Exam; readOnly: boolean; onReload: () => void }) {
  const toast = useToast();
  const nav = useNavigate();
  const [sheets, setSheets] = useState<SheetSummary[] | null>(null);
  const [roll, setRoll] = useState("");
  const [name, setName] = useState("");
  const [typed, setTyped] = useState("");
  const [files, setFiles] = useState<FileList | null>(null);
  const [batch, setBatch] = useState<FileList | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const approved = exam.status === "rubric_approved";

  const refresh = useCallback(() => api.get<SheetSummary[]>(`/exams/${exam.id}/sheets`).then(setSheets), [exam.id]);
  useEffect(() => { refresh(); }, [refresh]);
  const processing = sheets?.some((s) => s.state === "queued" || s.state === "evaluating") ?? false;
  useEffect(() => {
    if (!processing) return;
    const t = setInterval(refresh, 2500);
    return () => clearInterval(t);
  }, [processing, refresh]);

  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    const fd = new FormData();
    fd.set("roll_no", roll); fd.set("student_name", name); fd.set("typed_text", typed);
    Array.from(files ?? []).forEach((f) => fd.append("files", f));
    try {
      await api.form(`/exams/${exam.id}/sheets`, fd);
      setRoll(""); setName(""); setTyped(""); setFiles(null); (e.target as HTMLFormElement).reset();
      toast("Uploaded. Evaluating now."); refresh(); onReload();
    } catch (err) { setError(err instanceof ApiError ? err.message : "Upload failed"); } finally { setBusy(false); }
  }

  async function submitBatch() {
    if (!batch?.length) return;
    setBusy(true); setError("");
    const fd = new FormData();
    Array.from(batch).forEach((f) => fd.append("files", f));
    try {
      const r = await api.form<{ created: unknown[]; failed: { file: string; reason: string }[] }>(`/exams/${exam.id}/sheets/batch`, fd);
      if (r.failed.length) setError(r.failed.map((f) => `${f.file}: ${f.reason}`).join(" · "));
      toast(`${r.created.length} sheet(s) uploaded`, r.failed.length ? "bad" : "ok");
      setBatch(null); refresh(); onReload();
    } catch (err) { setError(err instanceof ApiError ? err.message : "Upload failed"); } finally { setBusy(false); }
  }

  if (!approved) return <Empty title={readOnly ? "Waiting for the rubric" : "Approve the rubric first"}>{readOnly ? "Answer sheets can be uploaded once the chief has approved the rubric." : "Answer sheets can be uploaded once the rubric is approved (step 2). This keeps every student marked against the same approved criteria."}</Empty>;

  return (
    <div className="space-y-6">
      {!readOnly && (
        <section className="card p-5">
          <h2 className="text-2xl font-semibold">Upload an answer sheet</h2>
          <form onSubmit={submit} className="mt-3 space-y-3">
            <div className="grid gap-3 sm:grid-cols-2">
              <div><label className="label" htmlFor="roll">Roll number</label><input id="roll" className="field" value={roll} onChange={(e) => setRoll(e.target.value)} required /></div>
              <div><label className="label" htmlFor="sname">Student name (optional)</label><input id="sname" className="field" value={name} onChange={(e) => setName(e.target.value)} /></div>
            </div>
            <div>
              <label className="label" htmlFor="pages">Scanned sheet: PDF or photos of every page</label>
              <input id="pages" type="file" multiple accept=".pdf,.png,.jpg,.jpeg" onChange={(e) => setFiles(e.target.files)} className="block w-full text-sm" />
            </div>
            <details className="text-sm"><summary className="cursor-pointer font-semibold text-gold-700">Or type the answers instead</summary>
              <textarea aria-label="Typed answers" rows={6} className="field mt-2 font-mono text-xs" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={"Q1. …\nQ2. …"} />
            </details>
            {error && <ErrorNote error={error} />}
            <button className="btn-primary" disabled={busy || !roll.trim() || (!files?.length && !typed.trim())}>{busy ? "Uploading…" : "Upload and evaluate"}</button>
          </form>
          <div className="mt-5 border-t border-cream-200 pt-4">
            <p className="label">Batch upload</p>
            <p className="mb-2 text-xs text-ink-600">One file per student. The file name becomes the roll number (e.g. <code>21BCA017.pdf</code>).</p>
            <div className="flex flex-wrap items-center gap-2">
              <input aria-label="Batch files" type="file" multiple accept=".pdf,.png,.jpg,.jpeg" onChange={(e) => setBatch(e.target.files)} className="text-sm" />
              <button className="btn-ghost btn-sm" disabled={busy || !batch?.length} onClick={submitBatch}>Upload batch</button>
            </div>
          </div>
        </section>
      )}

      <section>
        <h2 className="mb-3 text-2xl font-semibold">{readOnly ? "Answer sheets" : "Your answer sheets"} {sheets && <span className="font-sans text-base font-normal text-ink-600">({sheets.length})</span>}</h2>
        {exam.can_recheck && sheets && sheets.length > 0 && (() => {
          const open = sheets.filter((s) => s.state === "finalized" && !s.rechecked_at);
          return (
            <div className="mb-3 flex flex-wrap items-center gap-3 rounded-md border border-cream-300 bg-cream-50 px-3 py-2 text-sm">
              <span className="text-ink-600">Reviewing a sample is optional. Open any sheet to read it, edit it, or approve it as it is.</span>
              <button className="btn-gold btn-sm" disabled={open.length === 0} title={open.length === 0 ? "No finished, unapproved sheets yet" : undefined}
                onClick={() => nav(`/sheets/${open[Math.floor(Math.random() * open.length)].id}`)}>Pick a random sheet to review</button>
            </div>
          );
        })()}
        {!sheets ? <Spinner /> : sheets.length === 0 ? <Empty title="No answer sheets yet">{readOnly ? "Sheets appear here as the additionals upload and valuate them." : "Upload the first one above."}</Empty> : (
          <div className="card overflow-x-auto">
            <table className="w-full min-w-[680px]">
              <thead className="border-b border-cream-300"><tr><th className="th">Roll no</th><th className="th">Student</th>{readOnly && <th className="th">Examiner</th>}<th className="th">Status</th><th className="th">Verified</th><th className="th">Flagged</th><th className="th">Marks</th></tr></thead>
              <tbody className="divide-y divide-cream-200">
                {sheets.map((s) => (
                  <tr key={s.id} className="hover:bg-cream-100">
                    <td className="td"><Link className="font-semibold underline decoration-gold/60 underline-offset-2" to={`/sheets/${s.id}`}>{s.roll_no}</Link></td>
                    <td className="td">{s.student_name || "–"}</td>
                    {readOnly && <td className="td">{s.valuer.name} <span className="text-xs text-ink-600">· {s.valuer.staff_id}</span></td>}
                    <td className="td"><SheetBadge state={s.state} />{s.rechecked_at && <> <Badge tone="ok">Approved</Badge></>}{s.state === "error" && <p className="mt-1 max-w-xs text-xs text-bad">{s.error}</p>}</td>
                    <td className="td">{s.verified}/{s.questions}</td>
                    <td className="td">{s.flagged > 0 ? <Badge tone="warn">{s.flagged}</Badge> : "0"}</td>
                    <td className="td">{s.state === "finalized" ? <strong>{fmt(s.final_total)}</strong> : <span className="text-ink-600">{fmt(s.suggested_total)} <span className="text-xs">suggested</span></span>} / {fmt(s.max_total)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

// ---- 4. results ------------------------------------------------------------------------------
function ResultsTab({ exam }: { exam: Exam }) {
  const [data, setData] = useState<ResultsData | null>(null);
  useEffect(() => { api.get<ResultsData>(`/exams/${exam.id}/results`).then(setData); }, [exam.id]);
  if (!data) return <Spinner />;
  const st = data.stats;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[["Finalized", `${st.finalized}/${st.sheets}`], ["Average", fmt(st.average)], ["Highest", fmt(st.highest)], ["Lowest", fmt(st.lowest)]].map(([l, v]) => (
          <div key={l} className="card p-4"><p className="text-xs font-semibold uppercase tracking-wider text-ink-600">{l}</p><p className="font-serif text-3xl font-semibold">{v}</p></div>
        ))}
      </div>
      <div className="flex justify-end"><button className="btn-ghost btn-sm" disabled={!data.rows.length} onClick={() => download(`/exams/${exam.id}/results.csv`, `${exam.title}.csv`)}>Export CSV</button></div>
      {data.rows.length === 0 ? <Empty title="No results yet">Results appear once answer sheets are uploaded and verified.</Empty> : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-[640px]">
            <thead className="border-b border-cream-300"><tr><th className="th">Roll no</th><th className="th">Student</th>{data.questions.map((q) => <th key={q.id} className="th">Q{q.number} <span className="font-normal normal-case">/{fmt(q.max_marks)}</span></th>)}<th className="th">Total /{fmt(exam.total_marks)}</th><th className="th">Status</th></tr></thead>
            <tbody className="divide-y divide-cream-200">
              {data.rows.map((r) => (
                <tr key={r.sheet_id} className="hover:bg-cream-100">
                  <td className="td"><Link className="font-semibold underline decoration-gold/60 underline-offset-2" to={`/sheets/${r.sheet_id}`}>{r.roll_no}</Link></td>
                  <td className="td">{r.student_name || "–"}</td>
                  {r.marks.map((m) => <td key={m.question_id} className="td">{m.final !== null ? fmt(m.final) : <span className="text-ink-600" title={m.suggested !== null ? "AI suggestion, not yet verified" : m.status}>{m.suggested !== null ? `(${fmt(m.suggested)})` : m.status === "flagged" ? "⚑" : "–"}</span>}</td>)}
                  <td className="td font-semibold">{r.state === "finalized" ? fmt(r.final_total) : "–"}</td>
                  <td className="td"><SheetBadge state={r.state} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {st.tokens > 0 && (
        <p className="text-sm text-ink-600">
          AI usage for this exam so far: <strong className="text-ink">{fmtTokens(st.tokens)} tokens {fmtCost(st.cost_usd)}</strong>
          {st.prep_tokens > 0 && <> · paper and rubric {fmtTokens(st.prep_tokens)} {fmtCost(st.prep_cost_usd)}, valuation {fmtTokens(st.valuation_tokens)} {fmtCost(st.valuation_cost_usd)}</>}
          {st.cost_usd === null ? " (set the model's price in AI engine settings to see cost)" : st.sheets > 0 && <> · about {fmtCost(st.valuation_cost_usd !== null ? st.valuation_cost_usd / st.sheets : null)} per sheet</>}
        </p>
      )}
      <p className="text-xs text-ink-600">Marks in brackets are AI suggestions that a teacher has not verified yet. ⚑ means the question needs a teacher. Totals appear only when every question is verified.</p>
    </div>
  );
}
