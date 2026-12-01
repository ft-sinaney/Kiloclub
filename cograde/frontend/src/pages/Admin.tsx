import { useCallback, useEffect, useState } from "react";
import { ApiError, api } from "../api";
import { Field, MiniForm } from "../components/forms";
import { Badge, Empty, PageHeader, Spinner, useToast } from "../components/ui";
import type { User } from "../types";

/** The administrator's only job: appoint (and disable) chairpersons. Everything else belongs to the chairperson. */
export default function Admin() {
  const toast = useToast();
  const [list, setList] = useState<User[] | null>(null);
  const [f, setF] = useState({ name: "", email: "", password: "", staff_id: "" });
  const load = useCallback(() => { api.get<User[]>("/org/chairmen").then(setList); }, []);
  useEffect(() => { load(); }, [load]);

  async function toggle(u: User) {
    try { await api.patch(`/org/users/${u.id}`, { active: !u.active }); toast(u.active ? "Account disabled" : "Account enabled"); load(); }
    catch (err) { toast(err instanceof ApiError ? err.message : "Failed", "bad"); }
  }

  return (
    <>
      <PageHeader eyebrow="Administrator" title="Chairpersons" />
      <p className="mb-6 max-w-2xl text-sm text-ink-600">Appoint the chairperson of the exam camp. The chairperson then creates classes, subjects, exams and teacher accounts, and chooses the chiefs and additionals. Administrators do not see question papers, answer sheets or marks.</p>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <MiniForm title="Appoint a chairperson" submit="Create chairperson"
          onSubmit={async () => { await api.post("/org/chairmen", { ...f, staff_id: f.staff_id || null }); setF({ name: "", email: "", password: "", staff_id: "" }); toast("Chairperson account created"); load(); }}>
          <Field label="Name" value={f.name} set={(v) => setF({ ...f, name: v })} />
          <Field label="Email" type="email" value={f.email} set={(v) => setF({ ...f, email: v })} />
          <Field label="Temporary password (8+ characters)" type="password" value={f.password} set={(v) => setF({ ...f, password: v })} />
          <Field label="Staff ID (optional)" required={false} value={f.staff_id} set={(v) => setF({ ...f, staff_id: v })} hint="Leave empty to generate one, like CHM-0002." />
        </MiniForm>
        <section className="min-w-0">
          {!list ? <Spinner /> : list.length === 0 ? <Empty title="No chairperson yet">Create the first one on the left.</Empty> : (
            <div className="card overflow-x-auto">
              <table className="w-full min-w-[480px]">
                <thead className="border-b border-cream-300"><tr><th className="th">Name</th><th className="th">Staff ID</th><th className="th">Email</th><th className="th">Status</th><th className="th" /></tr></thead>
                <tbody className="divide-y divide-cream-200">
                  {list.map((u) => (
                    <tr key={u.id}>
                      <td className="td font-semibold">{u.name}</td><td className="td">{u.staff_id}</td><td className="td">{u.email}</td>
                      <td className="td">{u.active ? <Badge tone="ok">Active</Badge> : <Badge tone="bad">Disabled</Badge>}</td>
                      <td className="td"><button className="btn-ghost btn-sm" onClick={() => toggle(u)}>{u.active ? "Disable" : "Enable"}</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
