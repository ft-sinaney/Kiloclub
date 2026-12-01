import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { Field, MiniForm } from "../components/forms";
import { Empty, PageHeader, Spinner, useToast } from "../components/ui";
import type { CatalogDept } from "../types";

/** Chairperson: the structure of the camp (departments, classes, subjects) and the pool of teachers. */
export default function Setup() {
  const toast = useToast();
  const [tree, setTree] = useState<CatalogDept[] | null>(null);
  const load = useCallback(() => { api.get<CatalogDept[]>("/org/catalog").then(setTree); }, []);
  useEffect(() => { load(); }, [load]);
  const done = (msg: string) => { toast(msg); load(); };

  const [dept, setDept] = useState("");
  const [prog, setProg] = useState({ name: "", department_id: "" });
  const [sub, setSub] = useState({ name: "", code: "", semester: "1", program_id: "" });
  const programs = (tree ?? []).flatMap((d) => d.programs.map((p) => ({ ...p, dept: d.name })));

  return (
    <>
      <PageHeader eyebrow="Chairperson" title="Setup" />
      <p className="mb-6 max-w-2xl text-sm text-ink-600">Create the departments, classes and subjects the camp will valuate. Then use <strong>Team</strong> to allocate chiefs and additionals from the teachers, and <strong>Exams</strong> to create each exam and give it to a chief.</p>
      <div className="mb-8 grid gap-4 md:grid-cols-3">
        <MiniForm title="Department" submit="Add department" disabled={!dept.trim()} onSubmit={async () => { await api.post("/org/departments", { name: dept }); setDept(""); done("Department added"); }}>
          <Field label="Name" value={dept} set={setDept} />
        </MiniForm>
        <MiniForm title="Class" submit="Add class" disabled={!prog.department_id} onSubmit={async () => { await api.post("/org/programs", { name: prog.name, department_id: Number(prog.department_id) }); setProg({ name: "", department_id: "" }); done("Class added"); }}>
          <Field label="Name (e.g. BCA)" value={prog.name} set={(v) => setProg({ ...prog, name: v })} />
          <div><label className="label">Department<select className="field mt-1" value={prog.department_id} onChange={(e) => setProg({ ...prog, department_id: e.target.value })} required><option value="">Choose…</option>{(tree ?? []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label></div>
        </MiniForm>
        <MiniForm title="Subject" submit="Add subject" disabled={!sub.program_id} onSubmit={async () => { await api.post("/org/subjects", { ...sub, semester: Number(sub.semester), program_id: Number(sub.program_id) }); setSub({ name: "", code: "", semester: "1", program_id: "" }); done("Subject added"); }}>
          <Field label="Name" value={sub.name} set={(v) => setSub({ ...sub, name: v })} />
          <Field label="Code (unique)" required={false} value={sub.code} set={(v) => setSub({ ...sub, code: v })} />
          <Field label="Semester" type="number" value={sub.semester} set={(v) => setSub({ ...sub, semester: v })} />
          <div><label className="label">Class<select className="field mt-1" value={sub.program_id} onChange={(e) => setSub({ ...sub, program_id: e.target.value })} required><option value="">Choose…</option>{programs.map((p) => <option key={p.id} value={p.id}>{p.name} · {p.dept}</option>)}</select></label></div>
        </MiniForm>
      </div>

      {!tree ? <Spinner /> : tree.length === 0 ? <Empty title="Nothing yet">Add a department to begin.</Empty> : (
        <div className="space-y-5">
          {tree.map((d) => (
            <section key={d.id} className="card p-5">
              <h2 className="text-2xl font-semibold">{d.name}</h2>
              {d.programs.length === 0 && <p className="mt-2 text-sm text-ink-600">No classes yet.</p>}
              <div className="mt-3 grid gap-4 lg:grid-cols-2">
                {d.programs.map((p) => (
                  <div key={p.id} className="rounded-md border border-cream-200 bg-white p-3">
                    <h3 className="text-xl font-semibold">{p.name}</h3>
                    {p.subjects.length === 0 && <p className="text-sm text-ink-600">No subjects yet.</p>}
                    <ul className="mt-2 space-y-2 text-sm">
                      {p.subjects.map((s) => (
                        <li key={s.id}>
                          <p className="font-semibold">{s.name} <span className="font-normal text-ink-600">· {s.code || "no code"} · Sem {s.semester}</span></p>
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
    </>
  );
}
