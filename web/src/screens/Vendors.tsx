import { Landmark, Plus, Search, TriangleAlert, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { day, money } from "../format";
import { useStore } from "../store";

interface Vendor {
  id: string;
  name: string;
  status: "active" | "blocked" | "inactive";
  aliases: string[];
  mc: string | null;
  usdot: string | null;
  ein: string | null;
  domain: string | null;
  remitTo: string | null;
  bankLast4: string | null;
  taxExempt: boolean;
  allowInference: boolean;
  openPos: number;
  pos: number;
  invoices: number;
  held: number;
  approvedTotal: string;
  lastInvoice: string | null;
}

interface Waiting {
  name: string;
  invoices: string[];
}

const STATUS = {
  active: { word: "Active", tone: "bg-ok-tint text-ok" },
  blocked: { word: "Blocked", tone: "bg-stop-tint text-stop" },
  inactive: { word: "Inactive", tone: "bg-idle-tint text-idle" },
};

type Draft = {
  id: string | null;
  name: string;
  aliases: string;
  status: Vendor["status"];
  mc: string;
  usdot: string;
  ein: string;
  domain: string;
  remitTo: string;
  bankAccount: string;
  clearBank: boolean;
  bankLast4: string | null;
  taxExempt: boolean;
  allowInference: boolean;
  reason: string;
  recheck: boolean;
};

const blank = (name = ""): Draft => ({
  id: null,
  name,
  aliases: "",
  status: "active",
  mc: "",
  usdot: "",
  ein: "",
  domain: "",
  remitTo: "",
  bankAccount: "",
  clearBank: false,
  bankLast4: null,
  taxExempt: false,
  allowInference: false,
  reason: name ? "Seen on a held invoice; confirmed as a supplier" : "",
  recheck: true,
});

const fromVendor = (v: Vendor): Draft => ({
  ...blank(),
  id: v.id,
  name: v.name,
  aliases: v.aliases.join("\n"),
  status: v.status,
  mc: v.mc ?? "",
  usdot: v.usdot ?? "",
  ein: v.ein ?? "",
  domain: v.domain ?? "",
  remitTo: v.remitTo ?? "",
  bankLast4: v.bankLast4,
  taxExempt: v.taxExempt,
  allowInference: v.allowInference,
  reason: "",
});

/** Identifiers in one line: what the checks compare with each bill. */
function ids(v: Vendor) {
  return [v.mc && `MC ${v.mc}`, v.usdot && `USDOT ${v.usdot}`, v.ein && `EIN ${v.ein}`, v.domain].filter(Boolean).join(", ");
}

function Editor({ draft, lead, held, onClose, onSaved }: { draft: Draft; lead: boolean; held: number; onClose: () => void; onSaved: () => void }) {
  const { send, notify } = useStore();
  const [form, setForm] = useState(draft);
  const [busy, setBusy] = useState(false);
  useEffect(() => setForm(draft), [draft]);
  const set = <K extends keyof Draft>(key: K, value: Draft[K]) => setForm((f) => ({ ...f, [key]: value }));
  const adding = form.id === null;
  // Anyone may add a vendor; only the lead may change one (D-94).
  const editable = lead || adding;

  const save = async () => {
    if (!form.name.trim()) return notify("Give the vendor's name.", true);
    if (!form.reason.trim()) return notify("Say why the vendor is being added or changed.", true);
    setBusy(true);
    const body = {
      ...form,
      aliases: form.aliases.split(/[\n,]/).map((a) => a.trim()).filter(Boolean),
      recheck: form.recheck && held > 0,
    };
    const ok = await send(
      adding ? "/api/vendors" : `/api/vendors/${form.id}`,
      body,
      adding ? `${form.name.trim()} added` : "Vendor saved",
      adding ? "POST" : "PUT",
    );
    setBusy(false);
    if (ok) onSaved();
  };

  const text = (key: "name" | "mc" | "usdot" | "ein" | "domain", label: string, hint?: string, placeholder?: string) => (
    <label className="block text-body">
      <span className="font-medium">{label}</span>
      {hint && <span className="block text-meta text-slate">{hint}</span>}
      <input
        className="input mt-1 w-full"
        value={form[key]}
        disabled={!editable}
        placeholder={placeholder}
        onChange={(e) => set(key, e.target.value)}
        required={key === "name"}
      />
    </label>
  );

  return (
    <section className="panel mt-4 p-4 sm:p-5" aria-labelledby="vendor-form">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 id="vendor-form" className="text-section font-bold">
            {adding ? "Add a vendor" : lead ? `Change ${draft.name}` : draft.name}
          </h2>
          <p className="mt-0.5 max-w-[70ch] text-meta text-slate">
            Bills are matched to a vendor by name first. The numbers and domain below let the checks confirm a vendor whose name is
            printed differently or only shown as a logo, and hold a bill whose numbers do not match.
          </p>
        </div>
        <button className="btn btn-sm" onClick={onClose} aria-label="Close">
          <X size={14} aria-hidden />
        </button>
      </div>

      <div className="mt-4 grid gap-4 md:grid-cols-2">
        {text("name", "Legal or trading name", undefined, "Lone Star Drayage LLC")}
        <label className="block text-body">
          <span className="font-medium">Status</span>
          <select className="input mt-1 w-full" value={form.status} disabled={!editable} onChange={(e) => set("status", e.target.value as Draft["status"])}>
            <option value="active">Active: bills can be approved</option>
            <option value="blocked">Blocked: every bill is held</option>
            <option value="inactive">Inactive: every bill is held</option>
          </select>
        </label>
        <label className="block text-body md:col-span-2">
          <span className="font-medium">Other names on their bills</span>
          <span className="block text-meta text-slate">One per line: short names, trading names, the wording of a logo.</span>
          <textarea className="input mt-1 h-20 w-full py-2" value={form.aliases} disabled={!editable} onChange={(e) => set("aliases", e.target.value)} />
        </label>
        {text("mc", "MC number", "4 to 8 digits", "MC-123456")}
        {text("usdot", "USDOT number", "5 to 8 digits", "1234567")}
        {text("ein", "Tax ID (EIN)", "9 digits", "12-3456789")}
        {text("domain", "Email or web domain", "The part after @ on their emails", "lonestardrayage.com")}
        <label className="block text-body md:col-span-2">
          <span className="font-medium">Remit-to address</span>
          <textarea className="input mt-1 h-16 w-full py-2" value={form.remitTo} disabled={!editable} onChange={(e) => set("remitTo", e.target.value)} />
        </label>
        <div className="md:col-span-2">
          <label className="block text-body">
            <span className="flex items-center gap-1.5 font-medium">
              <Landmark size={15} aria-hidden /> Bank account number
            </span>
            <span className="block text-meta text-slate">
              {form.bankLast4
                ? `On file: ending ${form.bankLast4}. Leave blank to keep it. A bill paying elsewhere is held for a phone check.`
                : "None on file. Only the last four digits and a one-way fingerprint are kept; the number itself is never stored."}
            </span>
            <input
              className="input mt-1 w-full max-w-sm"
              type="password"
              autoComplete="off"
              inputMode="numeric"
              value={form.bankAccount}
              disabled={!editable}
              onChange={(e) => set("bankAccount", e.target.value)}
              placeholder={form.bankLast4 ? `•••• ${form.bankLast4}` : "Account number"}
            />
          </label>
          {form.bankLast4 && editable && (
            <label className="mt-2 flex items-center gap-2 text-body">
              <input type="checkbox" checked={form.clearBank} onChange={(e) => set("clearBank", e.target.checked)} />
              Remove the bank details on file
            </label>
          )}
        </div>
        <label className="flex items-start gap-2 text-body">
          <input type="checkbox" className="mt-1" checked={form.taxExempt} disabled={!editable} onChange={(e) => set("taxExempt", e.target.checked)} />
          <span>
            Tax exempt
            <span className="block text-meta text-slate">A bill from them that charges tax is held.</span>
          </span>
        </label>
        <label className="flex items-start gap-2 text-body">
          <input
            type="checkbox"
            className="mt-1"
            checked={form.allowInference}
            disabled={!editable}
            onChange={(e) => set("allowInference", e.target.checked)}
          />
          <span>
            Trust a PO found from the charges
            <span className="block text-meta text-slate">When a bill names no PO, the one its charges clearly fit is used without asking.</span>
          </span>
        </label>
      </div>

      {editable && (
        <div className="mt-5 border-t border-rule pt-4">
          <label className="block text-body">
            <span className="font-medium">Why?</span>
            <input
              className="input mt-1 w-full"
              value={form.reason}
              onChange={(e) => set("reason", e.target.value)}
              placeholder="For example: onboarded by procurement, contract signed"
            />
          </label>
          {held > 0 && (
            <label className="mt-3 flex items-start gap-2 text-body">
              <input type="checkbox" className="mt-1" checked={form.recheck} onChange={(e) => set("recheck", e.target.checked)} />
              <span>
                Check the {held} {held === 1 ? "bill" : "bills"} held for an unknown or blocked vendor again
              </span>
            </label>
          )}
          <div className="mt-4 flex flex-wrap gap-2">
            <button className="btn btn-primary" disabled={busy} onClick={() => void save()}>
              {adding ? "Add vendor" : "Save changes"}
            </button>
            <button className="btn" disabled={busy} onClick={onClose}>
              Cancel
            </button>
          </div>
        </div>
      )}
    </section>
  );
}

export function Vendors() {
  const { me, users, invoices } = useStore();
  const lead = users.find((u) => u.name === me)?.role === "lead";
  const [list, setList] = useState<Vendor[] | null>(null);
  const [waiting, setWaiting] = useState<Waiting[]>([]);
  const [failed, setFailed] = useState(false);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [query, setQuery] = useState("");

  const load = useCallback(async () => {
    try {
      const response = await fetch("/api/vendors");
      if (!response.ok) throw new Error(response.statusText);
      const body = await response.json();
      setList(body.vendors);
      setWaiting(body.unknown);
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, []);
  // Reload when invoices change, so names waiting for a vendor stay current.
  const signature = invoices.map((i) => `${i.id}:${i.status}`).join(",");
  useEffect(() => void load(), [load, signature]);

  const heldForVendor = invoices.filter(
    (i) => i.status === "exception" && i.rules.some((r) => r.id === "VENDOR_UNKNOWN" || r.id === "VENDOR_BLOCKED"),
  ).length;

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (list ?? []).filter((v) => !q || [v.name, ...v.aliases, ids(v)].join(" ").toLowerCase().includes(q));
  }, [list, query]);

  const grid = "lg:grid lg:grid-cols-[minmax(180px,1.6fr)_96px_minmax(150px,1.3fr)_104px_80px_96px_120px] lg:items-center lg:gap-x-3";

  return (
    <div className="w-full px-3 py-4 sm:px-5 sm:py-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-page font-bold leading-tight">Vendors</h1>
          <p className="mt-1 text-body text-slate">
            {list ? `${list.length} approved ${list.length === 1 ? "vendor" : "vendors"}. ` : ""}
            {lead ? "Only vendors here can have bills approved." : "Anyone can add a vendor; only the AP lead can change one."}
          </p>
        </div>
        <button className="btn btn-primary" onClick={() => setDraft(blank())}>
          <Plus size={15} aria-hidden /> Add vendor
        </button>
      </div>

      {waiting.length > 0 && (
        <section className="mt-4 rounded-panel border border-need/30 bg-need-tint p-4" aria-labelledby="waiting">
          <h2 id="waiting" className="flex items-center gap-2 text-body font-semibold text-need">
            <TriangleAlert size={16} aria-hidden /> Bills held for a vendor that is not on this list
          </h2>
          <ul className="mt-2 divide-y divide-need/15">
            {waiting.map((w) => (
              <li key={w.name} className="flex flex-wrap items-center justify-between gap-2 py-2 text-body">
                <span>
                  <span className="font-medium">{w.name}</span>{" "}
                  <span className="text-slate">
                    on{" "}
                    {w.invoices.map((id, n) => (
                      <span key={id}>
                        {n > 0 && ", "}
                        <Link className="text-interstate underline underline-offset-2" to={`/invoices/${id}`}>
                          {invoices.find((i) => i.id === id)?.number ?? `invoice ${id}`}
                        </Link>
                      </span>
                    ))}
                  </span>
                </span>
                <button className="btn btn-sm" onClick={() => setDraft(blank(w.name))}>
                  <Plus size={13} aria-hidden /> Add as a vendor
                </button>
              </li>
            ))}
          </ul>
          <p className="mt-1 text-meta text-slate">If it is a vendor you already have under another name, open the bill and choose Same company as.</p>
        </section>
      )}

      {draft && (
        <Editor
          draft={draft}
          lead={lead}
          held={heldForVendor}
          onClose={() => setDraft(null)}
          onSaved={() => {
            setDraft(null);
            void load();
          }}
        />
      )}

      <label className="relative mt-4 block max-w-sm">
        <span className="sr-only">Search vendors</span>
        <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate" aria-hidden />
        <input className="input w-full pl-9" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Name, other name, MC, USDOT or domain" />
      </label>

      <div className="panel mt-3 overflow-hidden">
        <div className={`hidden border-b border-rule px-4 py-2 text-meta text-slate ${grid}`} aria-hidden>
          <span>Vendor</span>
          <span>Status</span>
          <span>Identifiers</span>
          <span>Bank</span>
          <span className="text-right">POs open</span>
          <span className="text-right">Bills</span>
          <span className="text-right">Approved</span>
        </div>
        {failed && <p className="px-4 py-10 text-center">Vendors could not be loaded. Check that the server is running.</p>}
        {!failed && list === null && <p className="px-4 py-10 text-center">Loading</p>}
        {list && rows.length === 0 && (
          <p className="px-4 py-10 text-center">{query ? "No vendor matches your search." : "No vendors yet. Add the first one."}</p>
        )}
        <ul>
          {rows.map((v) => (
            <li key={v.id} className="border-b border-rule last:border-b-0">
              <button
                className={`grid w-full grid-cols-2 gap-x-3 gap-y-1 px-4 py-3 text-left text-body transition-colors hover:bg-dock ${grid} ${
                  draft?.id === v.id ? "bg-interstate-tint" : ""
                }`}
                onClick={() => setDraft(fromVendor(v))}
                aria-label={`${lead ? "Change" : "Show"} ${v.name}`}
              >
                <span className="min-w-0">
                  <span className="block truncate font-semibold">{v.name}</span>
                  {v.aliases.length > 0 && <span className="block truncate text-meta text-slate">Also: {v.aliases.join(", ")}</span>}
                </span>
                <span className="max-lg:text-right">
                  <span className={`inline-flex h-6 items-center rounded-full px-2.5 text-meta font-medium ${STATUS[v.status].tone}`}>
                    {STATUS[v.status].word}
                  </span>
                </span>
                <span className={`truncate text-meta ${ids(v) ? "" : "text-slate"}`}>{ids(v) || "None yet"}</span>
                <span className={`money text-meta ${v.bankLast4 ? "" : "text-slate"} max-lg:text-right`}>
                  {v.bankLast4 ? `•••• ${v.bankLast4}` : "None on file"}
                </span>
                <span className="money lg:text-right">
                  <span className="text-slate lg:hidden">POs open </span>
                  {v.openPos}
                  <span className="text-slate"> of {v.pos}</span>
                </span>
                <span className="money max-lg:text-right lg:text-right">
                  <span className="text-slate lg:hidden">Bills </span>
                  {v.invoices}
                  {v.held > 0 && <span className="block text-meta text-need">{v.held} held</span>}
                </span>
                <span className="money lg:text-right">
                  <span className="text-slate lg:hidden">Approved </span>
                  {money(v.approvedTotal)}
                  {v.lastInvoice && <span className="block text-meta text-slate">Last bill {day(v.lastInvoice.slice(0, 10))}</span>}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
