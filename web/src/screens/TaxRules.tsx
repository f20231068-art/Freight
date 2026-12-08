import { Pencil } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Markdown } from "../components/Markdown";
import { when } from "../format";
import { useStore } from "../store";

interface TaxRulesView {
  text: string;
  version: number;
  maxRate: string;
  fuelMaxRate: string;
  checking: boolean;
  held: number;
  history: { version: number; by: string | null; reason: string | null; at: string | null }[];
}

export function TaxRules() {
  const { me, users, send, notify } = useStore();
  const [rules, setRules] = useState<TaxRulesView | null>(null);
  const [failed, setFailed] = useState(false);
  const [draft, setDraft] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [recheck, setRecheck] = useState(true);
  const [busy, setBusy] = useState(false);
  const lead = users.find((u) => u.name === me)?.role === "lead";

  const load = useCallback(async () => {
    try {
      const response = await fetch("/api/tax-rules");
      if (!response.ok) throw new Error(response.statusText);
      setRules(await response.json());
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, []);
  useEffect(() => void load(), [load]);

  const save = async () => {
    if (draft === null) return;
    if (!reason.trim()) return notify("Say why the rules are changing.", true);
    setBusy(true);
    const held = rules?.held ?? 0;
    const done = recheck && held ? `Saved. ${held} held ${held === 1 ? "invoice is" : "invoices are"} being checked again.` : "Saved";
    const ok = await send("/api/tax-rules", { text: draft, reason, recheck }, done, "PUT");
    setBusy(false);
    if (ok) {
      setDraft(null);
      setReason("");
      await load();
    }
  };

  const latest = rules?.history[0];
  return (
    <div className="max-w-5xl px-3 py-4 sm:px-5 sm:py-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-page font-bold leading-tight">Tax rules</h1>
          {rules && (
            <p className="mt-1 text-body text-slate">
              {latest && latest.version > 0
                ? `Version ${latest.version}, changed by ${latest.by} ${when(latest.at!)}: ${latest.reason}`
                : "As first written. No changes yet."}
            </p>
          )}
        </div>
        {rules && draft === null && lead && (
          <button className="btn" onClick={() => setDraft(rules.text)}>
            <Pencil size={15} aria-hidden /> Edit the rules
          </button>
        )}
      </div>

      {failed && <p className="mt-4 text-body">The rules could not be loaded. Check that the server is running.</p>}
      {!rules && !failed && <p className="mt-4 text-body">Loading</p>}

      {rules && (
        <section className="panel mt-4 p-4 sm:p-5" aria-label="How the rules are used">
          <p className="max-w-[78ch] text-body">
            For each invoice, Gemini reads these rules and the invoice pages and chooses one of the five cases in section 7. Code then
            passes the invoice or holds it, and always holds tax above <strong>{rules.maxRate}%</strong> of the amount before tax (
            <strong>{rules.fuelMaxRate}%</strong> on fuel bills).
          </p>
          {!rules.checking && (
            <p className="mt-2 text-body font-medium text-need">
              The tax check is off on this server: it needs OPENROUTER_API_KEY, and CHECK_TAX is false or outside calls are off.
            </p>
          )}
          {!lead && <p className="mt-2 text-meta text-slate">Only the AP lead can change them.</p>}
        </section>
      )}

      {rules && draft !== null && (
        <section className="panel mt-4 p-4 sm:p-5" aria-labelledby="edit">
          <h2 id="edit" className="text-section font-bold">
            Edit the rules
          </h2>
          <p className="mt-0.5 text-meta text-slate">
            Written in Markdown. Keep both maximum rates in section 9 in the same form, such as more than **12%**, because code reads them.
          </p>
          <textarea
            className="input mt-3 h-[60vh] w-full font-mono text-meta leading-relaxed"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            spellCheck={false}
            aria-label="Tax rules"
          />
          <label className="mt-3 block text-body">
            <span className="font-medium">Why are they changing?</span>
            <input className="input mt-1 w-full" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="For example: Lonestar Drayage confirmed as a carrier" />
          </label>
          <label className="mt-3 flex items-start gap-2 text-body">
            <input type="checkbox" className="mt-1" checked={recheck} onChange={(e) => setRecheck(e.target.checked)} />
            <span>
              Check the {rules.held} held {rules.held === 1 ? "invoice" : "invoices"} again with the new rules. Approved and paid invoices are not
              checked again.
            </span>
          </label>
          <div className="mt-4 flex flex-wrap gap-2">
            <button className="btn btn-primary" disabled={busy} onClick={() => void save()}>
              Save the rules
            </button>
            <button className="btn" disabled={busy} onClick={() => setDraft(null)}>
              Cancel
            </button>
          </div>
        </section>
      )}

      {rules && draft === null && (
        <article className="panel mt-4 p-4 sm:p-6">
          <Markdown text={rules.text} />
        </article>
      )}

      {rules && rules.history.length > 1 && (
        <section className="mt-4" aria-labelledby="versions">
          <h2 id="versions" className="text-section font-bold">
            Earlier versions
          </h2>
          <ul className="mt-2 space-y-1 text-body">
            {rules.history.slice(1).map((v) => (
              <li key={v.version}>
                Version {v.version}
                {v.by ? `, ${v.by} ${when(v.at!)}` : ""}: {v.reason}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
