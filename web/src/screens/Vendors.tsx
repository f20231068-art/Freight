import { ChevronRight, Landmark, Pencil, Plus, Search, TriangleAlert, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { StatusPill } from "../components/StatusPill";
import { day, money, sumMoney } from "../format";
import { Back, useRememberList } from "../nav";
import { useStore } from "../store";
import { STATE, Usage, expiry } from "./PurchaseOrders";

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

/** The vendor list from the server, reloaded whenever an invoice changes state. */
function useVendors() {
  const { invoices } = useStore();
  const [list, setList] = useState<Vendor[] | null>(null);
  const [waiting, setWaiting] = useState<Waiting[]>([]);
  const [failed, setFailed] = useState(false);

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
  return { list, waiting, failed, load };
}

/** Bills held because their vendor is unknown or blocked: a vendor change can recheck them. */
function useHeldForVendor() {
  const { invoices } = useStore();
  return invoices.filter(
    (i) => i.status === "exception" && i.rules.some((r) => r.id === "VENDOR_UNKNOWN" || r.id === "VENDOR_BLOCKED"),
  ).length;
}

export function Vendors() {
  const { me, users, invoices } = useStore();
  const lead = users.find((u) => u.name === me)?.role === "lead";
  const { list, waiting, failed, load } = useVendors();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [query, setQuery] = useState("");
  const heldForVendor = useHeldForVendor();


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
              <Link
                to={`/vendors/${v.id}`}
                className={`grid w-full grid-cols-2 gap-x-3 gap-y-1 px-4 py-3 text-left text-body transition-colors hover:bg-dock ${grid}`}
              >
                <span className="min-w-0">
                  <span className="block truncate font-semibold text-interstate">{v.name}</span>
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
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

/** Whether a PO can still be billed: open or partly billed, and not past its expiry. */
const live = (o: { status: string; ended: boolean }) => !o.ended && (o.status === "open" || o.status === "partially_billed");

export function VendorPage() {
  const { id } = useParams();
  const { me, users, invoices, pos, loaded } = useStore();
  const lead = users.find((u) => u.name === me)?.role === "lead";
  const { list, failed, load } = useVendors();
  const held = useHeldForVendor();
  const [editing, setEditing] = useState(false);
  const vendor = list?.find((v) => v.id === id);

  const orders = useMemo(
    () =>
      pos
        .filter((p) => p.vendor === vendor?.name)
        // Open ones first, then the latest to expire.
        .sort((a, b) => Number(live(b)) - Number(live(a)) || (b.validTill ?? "").localeCompare(a.validTill ?? "")),
    [pos, vendor?.name],
  );
  const bills = useMemo(
    () => invoices.filter((i) => i.vendor === vendor?.name).sort((a, b) => b.received.localeCompare(a.received)),
    [invoices, vendor?.name],
  );
  useRememberList(bills.map((i) => i.id));

  if (!vendor)
    return (
      <div className="p-5">
        <h1 className="text-title font-bold">
          {failed ? "Vendors could not be loaded. Check that the server is running." : list && loaded ? "No such vendor" : "Loading"}
        </h1>
        <Link to="/vendors" className="btn mt-3">
          All vendors
        </Link>
      </div>
    );

  const open = orders.filter(live);
  const tiles: { label: string; value: string; note: string; dot?: string }[] = [
    { label: "Open POs", value: String(open.length), note: `of ${orders.length} issued` },
    { label: "Open PO value", value: money(sumMoney(open.map((o) => o.approved))), note: "Approved on open POs" },
    { label: "Cleared", value: money(sumMoney(orders.map((o) => o.paid))), note: "Paid, across all their POs", dot: "bg-interstate" },
    { label: "Approved, not cleared", value: money(sumMoney(orders.map((o) => o.unpaid))), note: "Waiting for payment", dot: "bg-ok" },
    { label: "Reserved", value: money(sumMoney(orders.map((o) => o.reserved))), note: "Still under review", dot: "bg-need" },
    { label: "Left on open POs", value: money(sumMoney(open.map((o) => o.available))), note: "Can still be billed", dot: "bg-edge" },
  ];
  const details: [string, string | null][] = [
    ["Other names on their bills", vendor.aliases.join(", ") || null],
    ["MC number", vendor.mc],
    ["USDOT number", vendor.usdot],
    ["Tax ID (EIN)", vendor.ein],
    ["Email or web domain", vendor.domain],
    ["Bank account", vendor.bankLast4 ? `Ending ${vendor.bankLast4}` : null],
    ["Remit-to address", vendor.remitTo],
    ["Tax", vendor.taxExempt ? "Exempt: a bill that charges tax is held" : "Not exempt"],
    ["PO found from the charges", vendor.allowInference ? "Trusted without asking" : "A person confirms it"],
  ];
  const grid = "xl:grid xl:grid-cols-[minmax(80px,0.9fr)_minmax(110px,1fr)_repeat(5,minmax(90px,1fr))_minmax(112px,1fr)] xl:items-center xl:gap-x-3";

  return (
    <div className="w-full px-3 py-4 sm:px-5">
      <div className="flex flex-wrap items-center gap-3">
        <Back to="/vendors" label="Vendors" />
        <h1 className="text-title font-bold">{vendor.name}</h1>
        <span className={`inline-flex h-6 items-center rounded-full px-2.5 text-meta font-medium ${STATUS[vendor.status].tone}`}>
          {STATUS[vendor.status].word}
        </span>
        <span className="ml-auto flex gap-2">
          {lead && !editing && (
            <button className="btn btn-sm" onClick={() => setEditing(true)}>
              <Pencil size={14} aria-hidden /> Edit vendor
            </button>
          )}
          <Link to="/purchase-orders/new" className="btn btn-sm btn-primary">
            <Plus size={14} aria-hidden /> New PO
          </Link>
        </span>
      </div>

      {editing && (
        <Editor
          draft={fromVendor(vendor)}
          lead={lead}
          held={held}
          onClose={() => setEditing(false)}
          onSaved={() => {
            setEditing(false);
            void load();
          }}
        />
      )}

      <dl className="panel mt-3 grid grid-cols-2 gap-px overflow-hidden bg-rule sm:grid-cols-3 xl:grid-cols-6">
        {tiles.map((t) => (
          <div key={t.label} className="bg-paper px-4 py-3">
            <dt className="flex items-center gap-1.5 text-meta text-slate">
              {t.dot && <span className={`size-2 rounded-full ${t.dot}`} aria-hidden />}
              {t.label}
            </dt>
            <dd className="money font-display text-title font-bold">{t.value}</dd>
            <dd className="text-meta text-slate">{t.note}</dd>
          </div>
        ))}
      </dl>

      <div className="mt-3 grid items-start gap-3 xl:grid-cols-[minmax(0,1fr)_380px]">
        <section className="panel min-w-0 overflow-hidden" aria-labelledby="vendor-pos">
          <h2 id="vendor-pos" className="px-4 pb-1 pt-3 text-section font-bold">
            Purchase orders issued to {vendor.name}
          </h2>
          <div className={`hidden border-b border-rule px-4 py-2 text-meta text-slate ${grid}`} aria-hidden>
            <span>PO</span>
            <span>Status</span>
            <span className="text-right">PO amount</span>
            <span className="text-right">Cleared</span>
            <span className="text-right">Not cleared</span>
            <span className="text-right">Reserved</span>
            <span className="text-right">Left</span>
            <span>Expires</span>
          </div>
          {orders.length === 0 && <p className="px-4 py-8 text-center text-body text-slate">No purchase orders issued to this vendor yet.</p>}
          <ul>
            {orders.map((order) => {
              const ends = expiry(order);
              const word = order.ended ? "Expired" : STATE[order.status];
              const cells: [string, string, string?][] = [
                ["PO amount", order.approved],
                ["Cleared", order.paid],
                ["Not cleared", order.unpaid],
                ["Reserved", order.reserved],
                ["Left", order.available, "font-semibold"],
              ];
              return (
                <li key={order.po} className="border-b border-rule last:border-b-0">
                  <Link
                    to={`/purchase-orders/${order.po}`}
                    className={`grid grid-cols-2 gap-x-3 gap-y-1 px-4 py-3 text-body transition-colors hover:bg-dock ${grid}`}
                  >
                    <span className="font-semibold text-interstate">{order.po}</span>
                    <span className="max-xl:text-right">
                      <span
                        className={`inline-flex h-6 items-center rounded-full px-2.5 text-meta font-medium ${
                          live(order) ? "bg-ok-tint text-ok" : "bg-idle-tint text-idle"
                        }`}
                      >
                        {word}
                      </span>
                    </span>
                    {cells.map(([name, value, extra]) => (
                      <span key={name} className={`money xl:text-right ${extra ?? (Number(value) ? "" : "text-slate")}`}>
                        <span className="text-slate xl:hidden">{name} </span>
                        {money(value)}
                      </span>
                    ))}
                    <span>
                      <span className="money block">{day(order.validTill)}</span>
                      {live(order) && <span className={`text-meta ${ends.tone}`}>{ends.words}</span>}
                    </span>
                    {[order.paid, order.unpaid, order.reserved].some(Number) && (
                      <span className="col-span-full pt-1">
                        <Usage order={order} />
                      </span>
                    )}
                  </Link>
                </li>
              );
            })}
          </ul>
        </section>

        <div className="space-y-3">
          <section className="panel p-4" aria-labelledby="vendor-details">
            <h2 id="vendor-details" className="text-section font-bold">
              Details
            </h2>
            <dl className="mt-1 divide-y divide-rule text-body">
              {details.map(([name, value]) => (
                <div key={name} className="py-2">
                  <dt className="text-meta text-slate">{name}</dt>
                  <dd className={`whitespace-pre-line break-words ${value ? "" : "text-slate"}`}>{value || "None on file"}</dd>
                </div>
              ))}
            </dl>
          </section>

          <section className="panel p-4" aria-labelledby="vendor-bills">
            <h2 id="vendor-bills" className="text-section font-bold">
              Bills from {vendor.name}
            </h2>
            {bills.length === 0 ? (
              <p className="mt-1 text-body text-slate">None yet.</p>
            ) : (
              <ul className="mt-1 divide-y divide-rule text-body">
                {bills.map((i) => (
                  <li key={i.id}>
                    <Link to={`/invoices/${i.id}`} className="flex items-center justify-between gap-2 py-2 hover:bg-dock">
                      <span className="min-w-0">
                        <span className="block truncate font-medium text-interstate">{i.number ?? i.file}</span>
                        <span className="text-meta text-slate">
                          {i.po ?? "No PO"} · {day(i.received.slice(0, 10))}
                        </span>
                      </span>
                      <span className="flex shrink-0 items-center gap-2">
                        <StatusPill status={i.paidAt ? "paid" : i.status} />
                        <span className="money">{money(i.amount)}</span>
                        <ChevronRight size={14} className="text-slate" aria-hidden />
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
