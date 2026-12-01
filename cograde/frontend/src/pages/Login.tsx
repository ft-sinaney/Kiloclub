import { useState, type FormEvent } from "react";
import { ApiError } from "../api";
import { useAuth } from "../auth";
import { Logo } from "../components/Layout";
import { ErrorNote } from "../components/ui";

const DEMO = import.meta.env.DEV || import.meta.env.VITE_DEMO_LOGINS === "1";
const ACCOUNTS = [
  ["Administrator", "admin"],
  ["Chairperson", "chairman"],
  ["Chief · Operating Systems", "rajan"],
  ["Chief · Data Structures", "gopal"],
  ["Additional · Anupama (OS)", "anupama"],
  ["Additional · Joseph (OS)", "joseph"],
  ["Additional · Divya (DS)", "divya"],
  ["Teacher in pool (no role yet)", "suresh"],
];

export default function Login() {
  const { signIn } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await signIn(email, password);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not sign in");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="flex flex-col justify-between bg-ink p-8 text-cream sm:p-12">
        <Logo />
        <div className="my-12 max-w-md">
          <p className="eyebrow">AI-assisted answer sheet evaluation</p>
          <h1 className="mt-3 text-5xl font-semibold leading-[1.05] sm:text-6xl">Understand the answer. Evaluate the knowledge.</h1>
          <p className="mt-5 text-cream/75">CoGrade reads handwritten answers, scores meaning against a rubric your teachers approve, and sends anything it cannot read safely to a person. The AI suggests. The teacher decides.</p>
        </div>
        <p className="text-xs text-cream/50">Mini Project · Team 2</p>
      </div>
      <div className="flex items-center justify-center p-6 sm:p-12">
        <div className="w-full max-w-sm">
          <h2 className="text-3xl font-semibold">Sign in</h2>
          <form onSubmit={submit} className="mt-6 space-y-4" noValidate>
            <div>
              <label htmlFor="email" className="label">Email or staff ID</label>
              <input id="email" type="text" autoComplete="username" className="field" value={email} onChange={(e) => setEmail(e.target.value)} required />
            </div>
            <div>
              <label htmlFor="password" className="label">Password</label>
              <input id="password" type="password" autoComplete="current-password" className="field" value={password} onChange={(e) => setPassword(e.target.value)} required />
            </div>
            {error && <ErrorNote error={error} />}
            <button className="btn-primary w-full" disabled={busy || !email || !password}>{busy ? "Signing in…" : "Sign in"}</button>
          </form>
          {DEMO && (
            <div className="mt-8 rounded-md border border-dashed border-gold/60 p-4">
              <p className="eyebrow mb-2">Demo accounts · password cograde123</p>
              <div className="flex flex-wrap gap-2">
                {ACCOUNTS.map(([label, mail]) => (
                  <button key={mail} type="button" className="btn-ghost btn-sm" onClick={() => { setEmail(mail + "@cograde.test"); setPassword("cograde123"); }}>{label}</button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
