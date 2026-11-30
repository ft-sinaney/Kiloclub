import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { ApiError, api } from "../api";
import { roleLabel, useAuth } from "../auth";
import { Badge, Empty, ErrorNote, PageHeader, Spinner, useToast } from "../components/ui";
import type { OrgDept, SubjectInfo, User } from "../types";

function MiniForm({ title, children, onSubmit, submit, disabled }: { title: string; children: ReactNode; onSubmit: () => Promise<void>; submit: string; disabled?: boolean }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function go(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try { await onSubmit(); } catch (err) { setError(err instanceof ApiError ? err.message : "Could not save"); } finally { setBusy(false); }
  }
  return (
    <form onSubmit={go} className="card space-y-3 p-4">
      <h3 className="text-xl font-semibold">{title}</h3>
      {children}
      {error && <ErrorNote error={error} />}
      <button className="btn-primary btn-sm" disabled={busy || disabled}>{submit}</button>
    </form>
  );
}

const Field = ({ label, value, set, type = "text" }: { label: string; value: string; set: (v: string) => void; type?: string }) => (
  <div><label className="label">{label}<input className="field mt-1 normal-case tracking-normal" type={type} value={value} onChange={(e) => set(e.target.value)} required /></label></div>
);

export default function Organisation() {
  const { user } = useAuth();
  const toast = useToast();
  const [tree, setTree] = useState<OrgDept[] | null>(null);
  const [teachers, setTeachers] = useState<User[]>([]);
  const load = useCallback(() => {
    api.get<OrgDept[]>("/org/tree").then(setTree);
    if (user && user.role !== "teacher") api.get<User[]>("/org/teachers").then(setTeachers);
  }, [user]);
  useEffect(() => { load(); }, [load]);

  const [dept, setDept] = useState("");
  const [hod, setHod] = useState({ name: "", email: "", password: "", department_id: "" });
  const [prog, setProg] = useState("");
  const [sub, setSub] = useState({ name: "", code: "", semester: "1", program_id: "" });
  const [tch, setTch] = useState({ name: "", email: "", password: "" });
  const [assign, setAssign] = useState<Record<number, string>>({});

  if (!user) return null;
  const done = (msg: string) => { toast(msg); load(); };
  const programs = (tree ?? []).flatMap((d) => d.programs);

  async function assignTeacher(s: SubjectInfo) {
    const id = assign[s.id];
    if (!id) return;
    try { await api.post(`/org/subjects/${s.id}/teachers`, { teacher_id: Number(id) }); setAssign({ ...assign, [s.id]: "" }); done("Teacher assigned"); }
    catch (err) { toast(err instanceof ApiError ? err.message : "Failed", "bad"); }
  }
  async function unassign(s: SubjectInfo, teacherId: number) {
    try { await api.del(`/org/subjects/${s.id}/teachers/${teacherId}`); done("Teacher removed from subject"); }
    catch (err) { toast(err instanceof ApiError ? err.message : "Failed", "bad"); }
  }

  return (
    <>
      <PageHeader eyebrow={`${roleLabel[user.role]}`} title="Organisation" />
      {user.role === "chief" && (
        <div className="mb-8 grid gap-4 md:grid-cols-2">
          <MiniForm title="Add a department" submit="Add department" disabled={!dept.trim()} onSubmit={async () => { await api.post("/org/departments", { name: dept }); setDept(""); done("Department added"); }}>
            <Field label="Department name" value={dept} set={setDept} />
          </MiniForm>
          <MiniForm title="Add a head of department" submit="Create HOD account" disabled={!hod.department_id} onSubmit={async () => { await api.post("/org/users", { ...hod, department_id: Number(hod.department_id) }); setHod({ name: "", email: "", password: "", department_id: "" }); done("HOD account created"); }}>
            <Field label="Name" value={hod.name} set={(v) => setHod({ ...hod, name: v })} />
            <Field label="Email" type="email" value={hod.email} set={(v) => setHod({ ...hod, email: v })} />
            <Field label="Temporary password (8+ characters)" type="password" value={hod.password} set={(v) => setHod({ ...hod, password: v })} />
            <div><label className="label">Department<select className="field mt-1" value={hod.department_id} onChange={(e) => setHod({ ...hod, department_id: e.target.value })} required><option value="">Choose…</option>{(tree ?? []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label></div>
          </MiniForm>
        </div>
      )}
      {user.role === "hod" && (
        <div className="mb-8 grid gap-4 md:grid-cols-3">
          <MiniForm title="Add a class" submit="Add class" disabled={!prog.trim()} onSubmit={async () => { await api.post("/org/programs", { name: prog }); setProg(""); done("Class added"); }}>
            <Field label="e.g. BCA, BSc CS" value={prog} set={setProg} />
          </MiniForm>
          <MiniForm title="Add a subject" submit="Add subject" disabled={!sub.program_id} onSubmit={async () => { await api.post("/org/subjects", { ...sub, semester: Number(sub.semester), program_id: Number(sub.program_id) }); setSub({ name: "", code: "", semester: "1", program_id: "" }); done("Subject added"); }}>
            <Field label="Subject name" value={sub.name} set={(v) => setSub({ ...sub, name: v })} />
            <Field label="Code" value={sub.code} set={(v) => setSub({ ...sub, code: v })} />
            <Field label="Semester" type="number" value={sub.semester} set={(v) => setSub({ ...sub, semester: v })} />
            <div><label className="label">Class<select className="field mt-1" value={sub.program_id} onChange={(e) => setSub({ ...sub, program_id: e.target.value })} required><option value="">Choose…</option>{programs.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label></div>
          </MiniForm>
          <MiniForm title="Add a teacher" submit="Create teacher account" onSubmit={async () => { await api.post("/org/users", tch); setTch({ name: "", email: "", password: "" }); done("Teacher account created"); }}>
            <Field label="Name" value={tch.name} set={(v) => setTch({ ...tch, name: v })} />
            <Field label="Email" type="email" value={tch.email} set={(v) => setTch({ ...tch, email: v })} />
            <Field label="Temporary password (8+ characters)" type="password" value={tch.password} set={(v) => setTch({ ...tch, password: v })} />
          </MiniForm>
        </div>
      )}

      {!tree ? <Spinner /> : tree.length === 0 ? <Empty title="Nothing here yet">{user.role === "chief" ? "Add a department to begin." : "You are not assigned to any subject yet."}</Empty> : (
        <div className="space-y-6">
          {tree.map((d) => (
            <section key={d.id} className="card p-5">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="text-2xl font-semibold">{d.name}</h2>
                <p className="text-sm text-ink-600">HOD: {d.hods.length ? d.hods.map((h) => h.name).join(", ") : "not assigned"}</p>
              </div>
              {d.programs.length === 0 && <p className="mt-2 text-sm text-ink-600">No classes yet.</p>}
              <div className="mt-3 grid gap-4 lg:grid-cols-2">
                {d.programs.map((p) => (
                  <div key={p.id} className="rounded-md border border-cream-200 bg-white p-3">
                    <h3 className="text-xl font-semibold">{p.name}</h3>
                    {p.subjects.length === 0 && <p className="text-sm text-ink-600">No subjects yet.</p>}
                    <ul className="mt-2 space-y-3">
                      {p.subjects.map((s) => (
                        <li key={s.id} className="text-sm">
                          <p className="font-semibold">{s.name} <span className="font-normal text-ink-600">· {s.code || "no code"} · Sem {s.semester}</span></p>
                          <div className="mt-1 flex flex-wrap items-center gap-1.5">
                            {s.teachers.length === 0 && <span className="text-xs text-warn">No teacher assigned</span>}
                            {s.teachers.map((t) => (
                              <Badge key={t.id} tone="gold">{t.name}{user.role === "hod" && <button className="ml-1.5 text-gold-700 hover:text-bad" aria-label={`Remove ${t.name} from ${s.name}`} onClick={() => unassign(s, t.id)}>×</button>}</Badge>
                            ))}
                          </div>
                          {user.role === "hod" && (
                            <div className="mt-1.5 flex gap-2">
                              <select aria-label={`Assign teacher to ${s.name}`} className="field py-1 text-xs" value={assign[s.id] ?? ""} onChange={(e) => setAssign({ ...assign, [s.id]: e.target.value })}>
                                <option value="">Assign a teacher…</option>
                                {teachers.filter((t) => !s.teachers.some((x) => x.id === t.id)).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                              </select>
                              <button className="btn-ghost btn-sm" disabled={!assign[s.id]} onClick={() => assignTeacher(s)}>Assign</button>
                            </div>
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            </section>
          ))}
        </div>
      )}
      <p className="mt-6 text-xs text-ink-600">Teachers assigned to the same subject share its exams, rubric and answer sheets.</p>
    </>
  );
}
