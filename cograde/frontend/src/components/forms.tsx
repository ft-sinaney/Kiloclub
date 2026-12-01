import { useState, type FormEvent, type ReactNode } from "react";
import { ApiError } from "../api";
import { ErrorNote } from "./ui";

export function MiniForm({ title, children, onSubmit, submit, disabled }: { title: string; children: ReactNode; onSubmit: () => Promise<void>; submit: string; disabled?: boolean }) {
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
      <button className="btn-primary btn-sm" disabled={busy || disabled}>{busy ? "Saving…" : submit}</button>
    </form>
  );
}

export function Field({ label, value, set, type = "text", required = true, hint }: { label: string; value: string; set: (v: string) => void; type?: string; required?: boolean; hint?: string }) {
  return (
    <div>
      <label className="label">{label}
        <input className="field mt-1 normal-case tracking-normal" type={type} value={value} onChange={(e) => set(e.target.value)} required={required} />
      </label>
      {hint && <p className="mt-1 text-xs text-ink-600">{hint}</p>}
    </div>
  );
}
