import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../api";
import type { AnswerStatus, SheetState } from "../types";

export function Spinner({ label = "Loading" }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-2 py-8 text-sm text-ink-600">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-gold border-t-transparent" />
      {label}…
    </div>
  );
}

export function ErrorNote({ error, problems }: { error: string; problems?: string[] }) {
  return (
    <div role="alert" className="rounded-md border border-bad/30 bg-bad/5 px-3 py-2 text-sm text-bad">
      <p className="font-semibold">{error}</p>
      {problems && problems.length > 0 && (
        <ul className="mt-1 list-disc pl-5 text-bad/90">{problems.map((p) => <li key={p}>{p}</li>)}</ul>
      )}
    </div>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "warn" | "ok"; children: ReactNode }) {
  const t = { info: "border-gold/40 bg-gold/10", warn: "border-warn/40 bg-warn/10", ok: "border-ok/30 bg-ok/10" }[tone];
  return <div className={`rounded-md border px-3 py-2 text-sm ${t}`}>{children}</div>;
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="card px-6 py-10 text-center">
      <p className="font-serif text-xl font-semibold">{title}</p>
      {children && <div className="mx-auto mt-2 max-w-md text-sm text-ink-600">{children}</div>}
    </div>
  );
}

const TONES = {
  neutral: "bg-cream-100 text-ink-600 border-cream-300",
  ok: "bg-ok/10 text-ok border-ok/30",
  warn: "bg-warn/10 text-warn border-warn/30",
  bad: "bg-bad/10 text-bad border-bad/30",
  gold: "bg-gold/15 text-gold-700 border-gold/40",
} as const;

export function Badge({ tone = "neutral", children }: { tone?: keyof typeof TONES; children: ReactNode }) {
  return <span className={`inline-flex items-center whitespace-nowrap rounded-full border px-2 py-0.5 text-xs font-semibold ${TONES[tone]}`}>{children}</span>;
}

export const SHEET_STATE: Record<SheetState, { label: string; tone: keyof typeof TONES }> = {
  uploaded: { label: "Uploaded", tone: "neutral" },
  queued: { label: "Queued", tone: "neutral" },
  evaluating: { label: "Evaluating…", tone: "gold" },
  error: { label: "Error", tone: "bad" },
  needs_attention: { label: "Needs your attention", tone: "warn" },
  ready_to_verify: { label: "Ready to verify", tone: "gold" },
  finalized: { label: "Finalized", tone: "ok" },
};

export function SheetBadge({ state }: { state: SheetState }) {
  const s = SHEET_STATE[state] ?? SHEET_STATE.uploaded;
  return <Badge tone={s.tone}>{s.label}</Badge>;
}

export function AnswerBadge({ status, review }: { status: AnswerStatus; review: boolean }) {
  if (status === "verified") return <Badge tone="ok">Verified</Badge>;
  if (status === "flagged") return <Badge tone="warn">Teacher needed</Badge>;
  if (review) return <Badge tone="warn">Review recommended</Badge>;
  return <Badge tone="gold">AI suggested</Badge>;
}

export function EXAM_STATUS(status: string) {
  if (status === "rubric_approved") return <Badge tone="ok">Rubric approved</Badge>;
  if (status === "rubric_draft") return <Badge tone="gold">Rubric awaiting approval</Badge>;
  return <Badge>Setting up</Badge>;
}

export const fmtTokens = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k` : String(n));
export const fmtCost = (c: number | null | undefined) => (c === null || c === undefined ? "" : c < 0.01 ? `≈ $${c.toFixed(4)}` : `≈ $${c.toFixed(2)}`);

export const fmt = (n: number | null | undefined) => (n === null || n === undefined ? "–" : Number.isInteger(n) ? String(n) : n.toFixed(1));

export function PageHeader({ eyebrow, title, children }: { eyebrow?: string; title: string; children?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        {eyebrow && <p className="eyebrow">{eyebrow}</p>}
        <h1 className="text-3xl font-semibold sm:text-4xl">{title}</h1>
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}

/** Fetch an authenticated image as a blob URL (plain <img> cannot send the Authorization header). */
export function useBlobUrl(path: string | null) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!path) return;
    let revoked: string | null = null;
    let cancelled = false;
    setUrl(null);
    setFailed(false);
    api.get<Blob>(path).then((b) => {
      if (cancelled) return;
      revoked = URL.createObjectURL(b);
      setUrl(revoked);
    }).catch(() => !cancelled && setFailed(true));
    return () => { cancelled = true; if (revoked) URL.revokeObjectURL(revoked); };
  }, [path]);
  return { url, failed };
}

// ---- toasts ---------------------------------------------------------------------------------
interface Toast { id: number; text: string; tone: "ok" | "bad" }
const ToastCtx = createContext<(text: string, tone?: "ok" | "bad") => void>(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((text: string, tone: "ok" | "bad" = "ok") => {
    const id = Date.now() + Math.random();
    setItems((s) => [...s, { id, text, tone }]);
    setTimeout(() => setItems((s) => s.filter((t) => t.id !== id)), 4500);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-50 flex max-w-sm flex-col gap-2" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`pointer-events-auto rounded-md px-4 py-2.5 text-sm font-medium shadow-lg ${t.tone === "ok" ? "bg-ink text-cream" : "bg-bad text-white"}`}>{t.text}</div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}


/** A simple dialog: Escape or a click outside closes it, and focus moves into it. */
export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("keydown", onKey); prev?.focus?.(); };
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-ink/50 p-4" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="modal-title" className="card max-h-[90vh] w-full max-w-md overflow-y-auto p-5 shadow-xl">
        <h2 id="modal-title" className="text-2xl font-semibold">{title}</h2>
        {children}
      </div>
    </div>
  );
}
