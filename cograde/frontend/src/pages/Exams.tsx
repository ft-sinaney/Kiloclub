import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, api } from "../api";
import { useAuth } from "../auth";
import { Badge, EXAM_STATUS, Empty, ErrorNote, PageHeader, Spinner, useToast } from "../components/ui";
import type { CampOverview, Exam, ExamSummary, SubjectInfo } from "../types";

const fmtDate = (d: string | null) => (d ? new Date(d + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" }) : "–");

/** Chairperson only. Class, subject, semester, dates, a unique name and number, and the chief who runs it. */
function NewExam({ subjects, chiefs, onCancel }: { subjects: SubjectInfo[]; chiefs: CampOverview["chiefs"]; onCancel: () => void }) {
  const nav = useNavigate();
  const toast = useToast();
  const classes = useMemo(() => {
    const m = new Map<number, string>();
    subjects.forEach((s) => m.set(s.program_id, `${s.program} · ${s.department}`));
    return [...m.entries()];
  }, [subjects]);
  const [classId, setClassId] = useState(String(classes[0]?.[0] ?? ""));
  const inClass = subjects.filter((s) => String(s.program_id) === classId);
  const [subject, setSubject] = useState(String(inClass[0]?.id ?? ""));
  const [semester, setSemester] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [title, setTitle] = useState("");
  const [number, setNumber] = useState("");
  const [chief, setChief] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const chosen = subjects.find((s) => String(s.id) === subject);

  useEffect(() => { // keep the subject valid when the class changes, and follow its semester
    const first = subjects.filter((s) => String(s.program_id) === classId)[0];
    if (!subjects.find((s) => String(s.id) === subject && String(s.program_id) === classId)) setSubject(String(first?.id ?? ""));
  }, [classId, subjects, subject]);

  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try {
      const exam = await api.post<Exam>("/exams", {
        subject_id: Number(subject), title, paper_number: number.trim() || null, chief_id: Number(chief),
        start_date: start, end_date: end, semester: semester ? Number(semester) : null,
      });
      toast(`Created ${exam.paper_number}. ${exam.chief?.name} can now upload the question paper.`);
      nav(`/exams/${exam.id}`);
    } catch (err) { setError(err instanceof ApiError ? err.message : "Could not create the exam"); setBusy(false); }
  }

  return (
    <form onSubmit={submit} className="card mb-6 space-y-4 p-5">
      <h2 className="text-2xl font-semibold">New exam</h2>
      <div className="grid gap-4 sm:grid-cols-3">
        <div><label htmlFor="class" className="label">Class</label>
          <select id="class" className="field" value={classId} onChange={(e) => setClassId(e.target.value)} required>{classes.map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></div>
        <div><label htmlFor="subject" className="label">Subject</label>
          <select id="subject" className="field" value={subject} onChange={(e) => setSubject(e.target.value)} required>{inClass.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></div>
        <div><label htmlFor="sem" className="label">Semester</label>
          <input id="sem" type="number" min={1} max={12} className="field" value={semester} onChange={(e) => setSemester(e.target.value)} placeholder={chosen ? `${chosen.semester} (from the subject)` : ""} /></div>
        <div><label htmlFor="start" className="label">Start date</label><input id="start" type="date" className="field" value={start} onChange={(e) => setStart(e.target.value)} required /></div>
        <div><label htmlFor="end" className="label">End date</label><input id="end" type="date" className="field" min={start} value={end} onChange={(e) => setEnd(e.target.value)} required /></div>
        <div><label htmlFor="chief" className="label">Chief</label>
          <select id="chief" className="field" value={chief} onChange={(e) => setChief(e.target.value)} required>
            <option value="">Choose a chief…</option>{chiefs.map((c) => <option key={c.user_id} value={c.user_id}>{c.chief_code} · {c.name}</option>)}
          </select></div>
        <div className="sm:col-span-2"><label htmlFor="title" className="label">Paper name (unique)</label>
          <input id="title" className="field" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. BCA Sem 3 · Operating Systems · Internal 1" required /></div>
        <div><label htmlFor="num" className="label">Paper number (unique)</label>
          <input id="num" className="field" value={number} onChange={(e) => setNumber(e.target.value)} placeholder="Empty to generate, like QP-0004" /></div>
      </div>
      {chiefs.length === 0 && <p className="rounded-md border border-warn/40 bg-warn/10 px-3 py-2 text-sm">No chiefs yet. Allocate one under <strong>Team</strong> first: the chief uploads the question paper and builds the rubric.</p>}
      <p className="text-xs text-ink-600">The chief you choose uploads the question paper, syllabus and answer key. The additionals under that chief can read them and valuate the answer sheets.</p>
      {error && <ErrorNote error={error} />}
      <div className="flex gap-2">
        <button className="btn-primary" disabled={busy || !title.trim() || !subject || !chief || !start || !end}>{busy ? "Creating…" : "Create exam"}</button>
        <button type="button" className="btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

export default function Exams() {
  const { user } = useAuth();
  const [exams, setExams] = useState<ExamSummary[] | null>(null);
  const [subjects, setSubjects] = useState<SubjectInfo[]>([]);
  const [chiefs, setChiefs] = useState<CampOverview["chiefs"]>([]);
  const [creating, setCreating] = useState(false);
  const isChairman = user?.role === "chairman";
  useEffect(() => {
    api.get<ExamSummary[]>("/exams").then(setExams);
    if (isChairman) {
      api.get<SubjectInfo[]>("/org/subjects").then(setSubjects);
      api.get<CampOverview>("/camp/overview").then((o) => setChiefs(o.chiefs));
    }
  }, [isChairman]);
  return (
    <>
      <PageHeader eyebrow={isChairman ? "Create exams and follow their progress" : "Your bubble's exams"} title="Exams">
        {isChairman && subjects.length > 0 && !creating && <button className="btn-primary" onClick={() => setCreating(true)}>New exam</button>}
      </PageHeader>
      {creating && <NewExam subjects={subjects} chiefs={chiefs} onCancel={() => setCreating(false)} />}
      {!exams ? <Spinner /> : exams.length === 0 ? (
        <Empty title="No exams yet">{isChairman ? (subjects.length === 0 ? "Create departments, classes and subjects in Setup first." : "Create an exam to begin.") : "Exams appear here once the chairperson gives one to your chief."}</Empty>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-[820px]">
            <thead className="border-b border-cream-300"><tr><th className="th">Paper no.</th><th className="th">Name</th><th className="th">Class · Subject</th><th className="th">Sem</th><th className="th">Dates</th><th className="th">Chief</th><th className="th">Sheets</th><th className="th">Status</th></tr></thead>
            <tbody className="divide-y divide-cream-200">
              {exams.map((e) => (
                <tr key={e.id} className="hover:bg-cream-100">
                  <td className="td font-mono text-xs">{e.paper_number}</td>
                  <td className="td"><Link to={`/exams/${e.id}`} className="font-semibold underline decoration-gold/60 underline-offset-2">{e.title}</Link></td>
                  <td className="td">{e.program}<span className="text-ink-600"> · {e.subject}</span></td>
                  <td className="td">{e.semester}</td>
                  <td className="td whitespace-nowrap">{fmtDate(e.start_date)} to {fmtDate(e.end_date)}</td>
                  <td className="td">{e.chief ? <Badge tone="gold">{e.chief.chief_code}</Badge> : "–"}</td>
                  <td className="td">{e.sheet_count}</td>
                  <td className="td">{EXAM_STATUS(e.status)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
