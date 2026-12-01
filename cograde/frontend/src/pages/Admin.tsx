import { useCallback, useEffect, useState } from "react";
import { ApiError, api } from "../api";
import { Field, MiniForm } from "../components/forms";
import { Badge, Empty, Modal, PageHeader, Spinner, useToast } from "../components/ui";
import type { CatalogDept, TeacherRow } from "../types";

function campBadge(t: TeacherRow) {
  if (t.role === "chairman") return <Badge tone="ok">Chairperson</Badge>;
  if (t.camp_role === "chief") return <Badge tone="gold">{t.chief_code}</Badge>;
  if (t.camp_role === "additional") return <Badge tone="gold">Additional</Badge>;
  return <Badge>Not allocated</Badge>;
}

/** The administrator manages teacher accounts and appoints ONE of them as chairperson. */
export default function Admin() {
  const toast = useToast();
  const [list, setList] = useState<TeacherRow[] | null>(null);
  const [depts, setDepts] = useState<{ id: number; name: string }[]>([]);
  const [f, setF] = useState({ name: "", email: "", password: "", staff_id: "", department_id: "" });
  const [pick, setPick] = useState<TeacherRow | null>(null);
  const load = useCallback(() => { api.get<TeacherRow[]>("/org/teachers").then(setList); }, []);
  useEffect(() => { load(); api.get<CatalogDept[]>("/org/catalog").then((c) => setDepts(c)).catch(() => setDepts([])); }, [load]);

  const chair = list?.find((t) => t.role === "chairman") ?? null;

  async function toggle(t: TeacherRow) {
    try { await api.patch(`/org/users/${t.id}`, { active: !t.active }); toast(t.active ? "Account disabled" : "Account enabled"); load(); }
    catch (err) { toast(err instanceof ApiError ? err.message : "Failed", "bad"); }
  }
  async function appoint(t: TeacherRow) {
    try { await api.post("/org/chairman", { user_id: t.id }); toast(`${t.name} is now the chairperson`); setPick(null); load(); }
    catch (err) { toast(err instanceof ApiError ? err.message : "Failed", "bad"); setPick(null); }
  }

  return (
    <>
      <PageHeader eyebrow="Administrator" title="Teachers" />
      <p className="mb-6 max-w-2xl text-sm text-ink-600">Everyone in the camp is a teacher. Add the teachers here, then appoint <strong>one</strong> of them as chairperson. The chairperson takes it from there: allocating chiefs and additionals, and creating the exams. Administrators do not see question papers, answer sheets or marks.</p>

      <section className="card mb-6 p-4">
        <p className="eyebrow">Chairperson</p>
        {chair ? <p className="mt-1 text-xl font-semibold">{chair.name} <span className="font-sans text-sm font-normal text-ink-600">· {chair.staff_id} · {chair.email}</span></p>
          : <p className="mt-1 text-ink-600">Not appointed yet. Choose a teacher below.</p>}
      </section>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <MiniForm title="Add a teacher" submit="Create teacher account"
          onSubmit={async () => { await api.post("/org/teachers", { ...f, staff_id: f.staff_id || null, department_id: f.department_id ? Number(f.department_id) : null }); setF({ name: "", email: "", password: "", staff_id: "", department_id: "" }); toast("Teacher added"); load(); }}>
          <Field label="Name" value={f.name} set={(v) => setF({ ...f, name: v })} />
          <Field label="Email" type="email" value={f.email} set={(v) => setF({ ...f, email: v })} />
          <Field label="Temporary password (8+ characters)" type="password" value={f.password} set={(v) => setF({ ...f, password: v })} />
          <Field label="Staff ID (optional)" required={false} value={f.staff_id} set={(v) => setF({ ...f, staff_id: v })} hint="Unique. Leave empty to generate one, like TCH-0011." />
          {depts.length > 0 && <div><label className="label">Department (optional)<select className="field mt-1" value={f.department_id} onChange={(e) => setF({ ...f, department_id: e.target.value })}><option value="">None</option>{depts.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label></div>}
        </MiniForm>

        <section className="min-w-0">
          {!list ? <Spinner /> : list.length === 0 ? <Empty title="No teachers yet">Add the first one on the left.</Empty> : (
            <div className="card overflow-x-auto">
              <table className="w-full min-w-[560px]">
                <thead className="border-b border-cream-300"><tr><th className="th">Name</th><th className="th">Staff ID</th><th className="th">Role in the camp</th><th className="th">Status</th><th className="th" /></tr></thead>
                <tbody className="divide-y divide-cream-200">
                  {list.map((t) => (
                    <tr key={t.id}>
                      <td className="td font-semibold">{t.name}<span className="block text-xs font-normal text-ink-600">{t.email}</span></td>
                      <td className="td">{t.staff_id}</td>
                      <td className="td">{campBadge(t)}</td>
                      <td className="td">{t.active ? <Badge tone="ok">Active</Badge> : <Badge tone="bad">Disabled</Badge>}</td>
                      <td className="td"><div className="flex flex-wrap gap-1.5">
                        {t.role !== "chairman" && <button className="btn-gold btn-sm" disabled={!t.active || t.camp_role !== null}
                          title={t.camp_role ? "Already a chief or additional" : undefined} onClick={() => setPick(t)}>Make chairperson</button>}
                        <button className="btn-ghost btn-sm" onClick={() => toggle(t)}>{t.active ? "Disable" : "Enable"}</button>
                      </div></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      {pick && (
        <Modal title="Appoint chairperson" onClose={() => setPick(null)}>
          <p className="mt-2 text-sm">Make <strong>{pick.name}</strong> ({pick.staff_id}) the chairperson?</p>
          {chair && <p className="mt-2 rounded-md border border-warn/40 bg-warn/10 px-3 py-2 text-sm">{chair.name} is the chairperson now and will go back to being an ordinary teacher.</p>}
          <div className="mt-4 flex gap-2"><button className="btn-primary" onClick={() => appoint(pick)}>Appoint</button><button className="btn-ghost" onClick={() => setPick(null)}>Cancel</button></div>
        </Modal>
      )}
    </>
  );
}
