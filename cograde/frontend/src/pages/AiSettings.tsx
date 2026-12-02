import { useCallback, useEffect, useState } from "react";
import { ApiError, api } from "../api";
import { useAuth } from "../auth";
import { Badge, ErrorNote, Notice, PageHeader, Spinner, useToast } from "../components/ui";
import type { AiProvider, AiSettingView, AiSettings } from "../types";

const LABEL: Record<AiProvider, string> = { claude: "Claude (Anthropic)", gemini: "Gemini (Google)", openai: "ChatGPT (OpenAI)", custom: "Custom server (OpenAI-compatible)" };

const NOTE: Record<AiProvider, string> = {
  claude: "Billed to the Anthropic account the key belongs to. Leave the model empty to use the cheapest current Claude model.",
  gemini: "Use a paid-tier key for real student sheets. Google's terms for free-tier keys let it use prompts to improve its products and have people read them, so keep the free tier for practice sheets.",
  openai: "Billed to the OpenAI account the key belongs to. Choose a model that can read images.",
  custom: "Any server that speaks the OpenAI chat format, for example a local model running in Ollama. Only an administrator can set this. A key is optional.",
};

/** One engine form. `scope` decides whose key it is: a teacher's own, or the camp default the admin provides. */
function EngineForm({ scope, current, onSaved }: { scope: "me" | "camp"; current: AiSettingView | null; onSaved: (s: AiSettings) => void }) {
  const toast = useToast();
  const providers: AiProvider[] = scope === "camp" ? ["claude", "gemini", "openai", "custom"] : ["claude", "gemini", "openai"];
  const [provider, setProvider] = useState<AiProvider>(current?.provider ?? "claude");
  const [model, setModel] = useState(current?.model ?? "");
  const [key, setKey] = useState("");
  const [url, setUrl] = useState(current?.base_url ?? "");
  const [pin, setPin] = useState(current?.price_in?.toString() ?? "");
  const [pout, setPout] = useState(current?.price_out?.toString() ?? "");
  const [models, setModels] = useState<string[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<"" | "save" | "check">("");
  useEffect(() => {
    setProvider(current?.provider ?? "claude"); setModel(current?.model ?? ""); setUrl(current?.base_url ?? "");
    setPin(current?.price_in?.toString() ?? ""); setPout(current?.price_out?.toString() ?? ""); setKey(""); setModels(null);
  }, [current]);

  const savedSameProvider = current?.provider === provider && current?.has_key;
  const base = `/ai/settings/${scope === "camp" ? "camp" : "me"}`;
  const body = () => ({ provider, model, api_key: key || null, base_url: url, price_in: pin === "" ? null : Number(pin), price_out: pout === "" ? null : Number(pout) });

  async function check() {
    setBusy("check"); setError(""); setModels(null);
    try {
      const r = await api.post<{ models: string[] }>("/ai/check", { scope, provider, api_key: key || null, base_url: url });
      setModels(r.models);
      toast(`Key works. ${r.models.length} model${r.models.length === 1 ? "" : "s"} available.`);
    } catch (err) { setError(err instanceof ApiError ? err.message : "Could not check the key"); } finally { setBusy(""); }
  }
  async function save() {
    setBusy("save"); setError("");
    try { const s = await api.put<AiSettings>(base, body()); onSaved(s); setKey(""); toast("AI engine saved"); }
    catch (err) { setError(err instanceof ApiError ? err.message : "Could not save"); } finally { setBusy(""); }
  }
  async function remove() {
    if (!confirm(scope === "camp" ? "Remove the camp default engine?" : "Remove your API key?")) return;
    try { onSaved(await api.del<AiSettings>(base)); toast("Removed"); } catch (err) { setError(err instanceof ApiError ? err.message : "Could not remove"); }
  }

  const needsModel = provider !== "claude";
  const canSave = (provider === "custom" ? !!url.trim() : !!key || savedSameProvider) && (!needsModel || !!model.trim());
  return (
    <section className="card p-5" aria-label={scope === "camp" ? "Camp default engine" : "Your engine"}>
      <h2 className="text-2xl font-semibold">{scope === "camp" ? "Camp default" : "Your API key"}</h2>
      <p className="mt-1 text-sm text-ink-600">{scope === "camp" ? "Used by every teacher who has not saved a key of their own." : "Used for your own work: a chief's paper and rubric, an additional's valuation. Replace it with another provider's key at any time."}</p>
      <div className="mt-4 space-y-4">
        <div>
          <label htmlFor={`prov-${scope}`} className="label">Provider</label>
          <select id={`prov-${scope}`} className="field" value={provider} onChange={(e) => { setProvider(e.target.value as AiProvider); setModels(null); setError(""); }}>
            {providers.map((p) => <option key={p} value={p}>{LABEL[p]}</option>)}
          </select>
          <p className="mt-1 text-xs text-ink-600">{NOTE[provider]}</p>
        </div>
        {provider === "custom" && (
          <div><label htmlFor="url" className="label">Server address</label>
            <input id="url" className="field" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="http://localhost:11434/v1" /></div>
        )}
        <div>
          <label htmlFor={`key-${scope}`} className="label">API key {provider === "custom" && "(optional)"}</label>
          <input id={`key-${scope}`} type="password" autoComplete="off" spellCheck={false} className="field font-mono" value={key} onChange={(e) => setKey(e.target.value)}
            placeholder={savedSameProvider ? `Saved (${current?.key_hint}). Leave empty to keep it.` : "Paste your key"} />
          <p className="mt-1 text-xs text-ink-600">Stored encrypted. It is never shown again, not even to administrators; only its last four characters.</p>
        </div>
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className="btn-ghost btn-sm" onClick={check} disabled={busy !== "" || (provider !== "custom" && !key && !savedSameProvider)}>{busy === "check" ? "Checking…" : "Check key and load models"}</button>
            {models && <Badge tone="ok">Key works</Badge>}
          </div>
        </div>
        <div>
          <label htmlFor={`model-${scope}`} className="label">Model {provider === "claude" && "(optional)"}</label>
          <input id={`model-${scope}`} list={`models-${scope}`} className="field font-mono" value={model} onChange={(e) => setModel(e.target.value)}
            placeholder={provider === "claude" ? "Default: the cheapest current Claude model" : "Choose from the list or type one"} />
          <datalist id={`models-${scope}`}>{(models ?? []).map((m) => <option key={m} value={m} />)}</datalist>
          {models && <p className="mt-1 text-xs text-ink-600">{models.length} available to this key. Start typing to filter.</p>}
        </div>
        <details className="text-sm">
          <summary className="cursor-pointer font-semibold text-gold-700">Prices, to show cost (optional)</summary>
          <p className="mt-2 text-xs text-ink-600">US dollars per million tokens, from your provider's price list. Known Claude models are priced automatically.</p>
          <div className="mt-2 grid grid-cols-2 gap-3">
            <div><label htmlFor={`pin-${scope}`} className="label">Input</label><input id={`pin-${scope}`} inputMode="decimal" className="field" value={pin} onChange={(e) => setPin(e.target.value)} /></div>
            <div><label htmlFor={`pout-${scope}`} className="label">Output</label><input id={`pout-${scope}`} inputMode="decimal" className="field" value={pout} onChange={(e) => setPout(e.target.value)} /></div>
          </div>
        </details>
        {error && <ErrorNote error={error} />}
        <div className="flex flex-wrap gap-2">
          <button className="btn-primary" onClick={save} disabled={busy !== "" || !canSave}>{busy === "save" ? "Saving…" : current ? "Save changes" : "Save"}</button>
          {current && <button className="btn-danger" onClick={remove} disabled={busy !== ""}>Remove</button>}
        </div>
      </div>
    </section>
  );
}

/** How handwriting is read. The admin chooses; everyone sees it. Free readers run on the server and cost nothing. */
function ReaderCard({ reader, canChange, onSaved }: { reader: AiSettings["reader"]; canChange: boolean; onSaved: (s: AiSettings) => void }) {
  const toast = useToast();
  const [pick, setPick] = useState(reader.current);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => setPick(reader.current), [reader.current]);
  async function save() {
    setBusy(true); setError("");
    try { onSaved(await api.put<AiSettings>("/ai/reader", { reader: pick })); toast("Handwriting reader saved"); }
    catch (err) { setError(err instanceof ApiError ? err.message : "Could not save"); } finally { setBusy(false); }
  }
  return (
    <section className="card p-5" aria-label="Handwriting reader">
      <h2 className="text-2xl font-semibold">Handwriting reader</h2>
      <p className="mt-1 text-sm text-ink-600">Who turns a scanned page into text. After that, the AI model (if you have a key) marks the text against the rubric. Whatever reads the page, anything unreadable or doubtful goes to the teacher instead of being guessed.</p>
      <fieldset className="mt-4 space-y-2" disabled={!canChange}>
        <legend className="sr-only">Handwriting reader</legend>
        {reader.options.map((o) => (
          <label key={o.id} className={`flex cursor-pointer gap-3 rounded-md border p-3 ${pick === o.id ? "border-ink bg-white" : "border-cream-300"} ${!o.available ? "opacity-60" : ""}`}>
            <input type="radio" name="reader" className="mt-1" value={o.id} checked={pick === o.id} disabled={!o.available} onChange={() => setPick(o.id)} />
            <span className="text-sm">
              <span className="font-semibold">{o.label}</span> {o.id === reader.current && <Badge tone="ok">In use</Badge>} {!o.available && <Badge tone="warn">Not installed</Badge>}
              {o.hint && <span className="mt-0.5 block text-xs text-ink-600">{o.hint}</span>}
            </span>
          </label>
        ))}
      </fieldset>
      {canChange ? (
        <>
          {error && <div className="mt-3"><ErrorNote error={error} /></div>}
          <button className="btn-primary mt-3" onClick={save} disabled={busy || pick === reader.current}>{busy ? "Saving…" : "Use this reader"}</button>
        </>
      ) : <p className="mt-3 text-xs text-ink-600">Only the administrator can change this.</p>}
      <p className="mt-3 text-xs text-ink-600">Free readers cost nothing but are weaker on messy handwriting, so more answers will be sent to teachers. The AI reader is better on handwriting and costs a few cents per sheet.</p>
    </section>
  );
}

export default function AiSettingsPage() {
  const { user } = useAuth();
  const [s, setS] = useState<AiSettings | null>(null);
  const load = useCallback(() => { api.get<AiSettings>("/ai/settings").then(setS); }, []);
  useEffect(() => { load(); }, [load]);
  if (!user) return null;
  if (!s) return <><PageHeader eyebrow={user.role === "admin" ? "Administrator" : "Your account"} title="AI engine" /><Spinner /></>;
  const eff = s.effective;
  const isAdmin = user.role === "admin";
  return (
    <>
      <PageHeader eyebrow={isAdmin ? "Administrator" : "Your account"} title="AI engine" />
      <p className="mb-6 max-w-2xl text-sm text-ink-600">CoGrade needs an AI model to read handwriting and mark by meaning. Whoever does the work uses their own key if they have saved one; otherwise the camp default the administrator provides; otherwise the offline baseline, which cannot read handwriting.</p>

      {!isAdmin && (
        <div className="mb-6">
          {eff.engine ? (
            <Notice tone={eff.reads_handwriting ? "ok" : "warn"}>
              <strong>Right now your work uses {eff.engine}</strong>{eff.source ? ` (${eff.source})` : ""}.
              {!eff.reads_handwriting && " It cannot read handwriting: scanned answers will be sent to you to type in. Add a key below to change that."}
            </Notice>
          ) : <ErrorNote error={eff.error ?? "No AI engine is available."} />}
        </div>
      )}
      {isAdmin && s.camp === null && <div className="mb-6"><Notice tone="warn">No camp default yet. Teachers without their own key will get the offline baseline, which cannot read handwriting.</Notice></div>}

      <div className="grid gap-6 lg:grid-cols-2">
        <ReaderCard reader={s.reader} canChange={isAdmin} onSaved={setS} />
        {isAdmin ? <EngineForm scope="camp" current={s.camp} onSaved={setS} /> : (
          <>
            <EngineForm scope="me" current={s.mine} onSaved={setS} />
            {s.camp && <section className="card h-fit p-5"><h2 className="text-2xl font-semibold">Camp default</h2><p className="mt-1 text-sm text-ink-600">The administrator provides <strong>{LABEL[s.camp.provider]}</strong>{s.camp.model && <> ({s.camp.model})</>} for anyone without a key of their own.</p></section>}
          </>
        )}
        <section className="card h-fit p-5">
          <h2 className="text-2xl font-semibold">Good to know</h2>
          <ul className="mt-2 list-disc space-y-2 pl-5 text-sm text-ink-700">
            <li><strong>Cost is billed by the provider</strong> to the account the key belongs to. CoGrade shows tokens and an estimated cost on each sheet and exam.</li>
            <li><strong>Switching is safe.</strong> Sheets keep the name of the engine that marked them. Re-evaluate a sheet to mark it again with the new one. Using different engines inside one exam can mark slightly differently, so the chief may prefer to settle on one.</li>
            <li><strong>Keys are private.</strong> They are stored encrypted, shown only as their last four characters, and cannot be read by anyone else, administrators included.</li>
            <li>Pasting a key sends it to this server, so use CoGrade over HTTPS.</li>
          </ul>
        </section>
      </div>
    </>
  );
}
