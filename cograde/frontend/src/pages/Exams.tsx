import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, api } from "../api";
import { useAuth } from "../auth";
import { EXAM_STATUS, Empty, ErrorNote, PageHeader, Spinner, useToast } from "../components/ui";
import type { Exam, ExamSummary, SubjectInfo } from "../types";

function NewExam({ subjects, onCancel }: { subjects: SubjectInfo[]; onCancel: () => void }) {
  const nav = useNavigate();
  const toast = useToast();
  const [subject, setSubject] = useState(String(subjects[0]?.id ?? ""));
  const [title, setTitle] = useState("");
  const [qpText, setQpText] = useState("");
  const [sylText, setSylText] = useState("");
  const [qpFiles, setQpFiles] = useState<FileList | null>(null);
  const [sylFiles, setSylFiles] = useState<FileList | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const fd = new FormData();
    fd.set("subject_id", subject);
    fd.set("title", title);
    fd.set("qp_text", qpText);
    fd.set("syllabus_text", sylText);
    Array.from(qpFiles ?? []).forEach((f) => fd.append("qp_files", f));
    Array.from(sylFiles ?? []).forEach((f) => fd.append("syllabus_files", f));
    try {
      const exam = await api.form<Exam>("/exams", fd);
      toast(exam.warning ? "Exam created. Check the questions below." : "Exam created. Questions read from the paper.", exam.warning ? "bad" : "ok");
      nav(`/exams/${exam.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create the exam");
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="card mb-6 space-y-4 p-5">
      <h2 className="text-2xl font-semibold">New exam</h2>
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor="subject" className="label">Subject</label>
          <select id="subject" className="field" value={subject} onChange={(e) => setSubject(e.target.value)} required>
            {subjects.map((s) => <option key={s.id} value={s.id}>{s.name} · {s.program} · Sem {s.semester}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="title" className="label">Exam title</label>
          <input id="title" className="field" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Internal Test 1" required />
        </div>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <fieldset className="space-y-2">
          <legend className="label">1 · Question paper</legend>
          <input aria-label="Question paper files" type="file" accept=".pdf,.png,.jpg,.jpeg,.txt" multiple onChange={(e) => setQpFiles(e.target.files)} className="block w-full text-sm" />
          <label htmlFor="qpt" className="text-xs text-ink-600">Or paste the questions</label>
          <textarea id="qpt" rows={5} className="field font-mono text-xs" value={qpText} onChange={(e) => setQpText(e.target.value)} placeholder={"1. Explain the working of an Operating System. [5 marks]\n2. …"} />
        </fieldset>
        <fieldset className="space-y-2">
          <legend className="label">2 · Syllabus for this exam</legend>
          <input aria-label="Syllabus files" type="file" accept=".pdf,.png,.jpg,.jpeg,.txt" multiple onChange={(e) => setSylFiles(e.target.files)} className="block w-full text-sm" />
          <label htmlFor="syt" className="text-xs text-ink-600">Or paste the syllabus text</label>
          <textarea id="syt" rows={5} className="field font-mono text-xs" value={sylText} onChange={(e) => setSylText(e.target.value)} />
        </fieldset>
      </div>
      <p className="text-xs text-ink-600">Teachers on the same subject share this exam, its rubric and its answer sheets, so only one of them needs to upload it.</p>
      {error && <ErrorNote error={error} />}
      <div className="flex gap-2">
        <button className="btn-primary" disabled={busy || !title.trim() || !subject}>{busy ? "Reading papers…" : "Create exam"}</button>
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
  const writable = subjects.filter((s) => s.can_write);
  return (
    <>
      <PageHeader eyebrow="Question papers, rubrics and answer sheets" title="Exams">
        {user?.role !== "chief" && writable.length > 0 && !creating && <button className="btn-primary" onClick={() => setCreating(true)}>New exam</button>}
      </PageHeader>
      {creating && <NewExam subjects={writable} onCancel={() => setCreating(false)} />}
      {!exams ? <Spinner /> : exams.length === 0 ? (
        <Empty title="No exams yet">{user?.role === "chief" ? "Exams created by HODs and teachers will appear here." : writable.length === 0 ? "You are not assigned to any subject yet. Ask your HOD to assign you." : "Create an exam to upload its question paper and syllabus."}</Empty>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-[640px]">
            <thead className="border-b border-cream-300"><tr><th className="th">Exam</th><th className="th">Subject · Class</th><th className="th">Marks</th><th className="th">Sheets</th><th className="th">Status</th></tr></thead>
            <tbody className="divide-y divide-cream-200">
              {exams.map((e) => (
                <tr key={e.id} className="hover:bg-cream-100">
                  <td className="td"><Link to={`/exams/${e.id}`} className="font-semibold underline decoration-gold/60 underline-offset-2">{e.title}</Link></td>
                  <td className="td">{e.subject}<span className="text-ink-600"> · {e.program} · {e.department}</span></td>
                  <td className="td">{e.total_marks}</td><td className="td">{e.sheet_count}</td><td className="td">{EXAM_STATUS(e.status)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
