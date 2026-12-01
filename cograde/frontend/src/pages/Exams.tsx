import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, api } from "../api";
import { useAuth } from "../auth";
import { Badge, EXAM_STATUS, Empty, ErrorNote, PageHeader, Spinner, useToast } from "../components/ui";
import type { Exam, ExamSummary, SubjectInfo } from "../types";

/** Chairperson only: a question paper starts as a named, numbered shell; the chief fills it in. */
function NewExam({ subjects, onCancel }: { subjects: SubjectInfo[]; onCancel: () => void }) {
  const nav = useNavigate();
  const toast = useToast();
  const [subject, setSubject] = useState(String(subjects[0]?.id ?? ""));
  const [title, setTitle] = useState("");
  const [number, setNumber] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const chosen = subjects.find((s) => String(s.id) === subject);

  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try {
      const exam = await api.post<Exam>("/exams", { subject_id: Number(subject), title, paper_number: number.trim() || null });
      toast(`Created ${exam.paper_number}. The chief can now upload the question paper.`);
      nav(`/exams/${exam.id}`);
    } catch (err) { setError(err instanceof ApiError ? err.message : "Could not create the exam"); setBusy(false); }
  }

  return (
    <form onSubmit={submit} className="card mb-6 space-y-4 p-5">
      <h2 className="text-2xl font-semibold">New question paper</h2>
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="sm:col-span-1">
          <label htmlFor="subject" className="label">Subject</label>
          <select id="subject" className="field" value={subject} onChange={(e) => setSubject(e.target.value)} required>
            {subjects.map((s) => <option key={s.id} value={s.id}>{s.name} · {s.program} · Sem {s.semester}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="title" className="label">Paper name (unique)</label>
          <input id="title" className="field" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Operating Systems · Internal Test 1" required />
        </div>
        <div>
          <label htmlFor="num" className="label">Paper number (unique)</label>
          <input id="num" className="field" value={number} onChange={(e) => setNumber(e.target.value)} placeholder="Leave empty to generate, like QP-0004" />
        </div>
      </div>
      {chosen && chosen.chiefs.length === 0 && <p className="rounded-md border border-warn/40 bg-warn/10 px-3 py-2 text-sm">This subject has no chief yet. Assign one under <strong>Team</strong>, otherwise nobody can upload its question paper.</p>}
      {chosen && chosen.chiefs.length > 0 && <p className="text-xs text-ink-600">Chief: {chosen.chiefs.map((c) => c.name).join(", ")} will upload the question paper and syllabus and build the rubric.</p>}
      {error && <ErrorNote error={error} />}
      <div className="flex gap-2">
        <button className="btn-primary" disabled={busy || !title.trim() || !subject}>{busy ? "Creating…" : "Create exam"}</button>
        <button type="button" className="btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

export default function Exams() {
  const { user } = useAuth();
  const [exams, setExams] = useState<ExamSummary[] | null>(null);
  const [subjects, setSubjects] = useState<SubjectInfo[]>([]);
  const [creating, setCreating] = useState(false);
  useEffect(() => {
    api.get<ExamSummary[]>("/exams").then(setExams);
    api.get<SubjectInfo[]>("/org/subjects").then(setSubjects);
  }, []);
  const isChairman = user?.role === "chairman";
  return (
    <>
      <PageHeader eyebrow={isChairman ? "Create papers and follow their progress" : "Your question papers"} title="Exams">
        {isChairman && subjects.length > 0 && !creating && <button className="btn-primary" onClick={() => setCreating(true)}>New exam</button>}
      </PageHeader>
      {creating && <NewExam subjects={subjects} onCancel={() => setCreating(false)} />}
      {!exams ? <Spinner /> : exams.length === 0 ? (
        <Empty title="No exams yet">{isChairman ? (subjects.length === 0 ? "Create classes and subjects in Setup first." : "Create an exam to begin.") : "Exams for the papers you are assigned to will appear here."}</Empty>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-[700px]">
            <thead className="border-b border-cream-300"><tr><th className="th">Paper no.</th><th className="th">Name</th><th className="th">Subject · Class</th><th className="th">Marks</th><th className="th">Sheets</th>{!isChairman && <th className="th">Your role</th>}<th className="th">Status</th></tr></thead>
            <tbody className="divide-y divide-cream-200">
              {exams.map((e) => (
                <tr key={e.id} className="hover:bg-cream-100">
                  <td className="td font-mono text-xs">{e.paper_number}</td>
                  <td className="td"><Link to={`/exams/${e.id}`} className="font-semibold underline decoration-gold/60 underline-offset-2">{e.title}</Link></td>
                  <td className="td">{e.subject}<span className="text-ink-600"> · {e.program}</span></td>
                  <td className="td">{e.total_marks || "–"}</td><td className="td">{e.sheet_count}</td>
                  {!isChairman && <td className="td">{e.my_role ? <Badge tone="gold">{e.my_role === "chief" ? "Chief" : "Additional"}</Badge> : "–"}</td>}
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
