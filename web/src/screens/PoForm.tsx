import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import type { ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Back, previousPage } from "../nav";
import { useStore } from "../store";
import type { PurchaseOrder, TermKey } from "../types";

const EXTRAS = ["detention", "layover", "lumper", "tonu", "liftgate", "inside_delivery", "hazmat", "tolls", "chassis", "demurrage", "documentation_fee", "terminal_fee"];

interface LineForm {
  no: number | null;
  description: string;
  unit: string;
  rate: string;
  maxQty: string;
  maxAmount: string;
}

const BLANK: LineForm = { no: null, description: "", unit: "load", rate: "", maxQty: "", maxAmount: "" };

function initial(order: PurchaseOrder | undefined, nextPo: string, vendor: string) {
  const today = new Date().toISOString().slice(0, 10);
  const terms = (key: TermKey) => order?.terms[key] ?? "";
  return {
    po: order?.po ?? nextPo,
    vendor: order?.vendor ?? vendor,
    approved: order?.approved ?? "",
    currency: order?.currency ?? "USD",
    basis: order?.basis ?? "net",
    validFrom: order?.validFrom ?? today,
    validTill: order?.validTill ?? "",
    status: order?.status === "closed" || order?.status === "cancelled" ? order.status : "open",
    tolerancePct: order?.tolerancePct ?? "2",
    toleranceCap: order?.toleranceCap ?? "500.00",
    rateThreshold: order?.rateThreshold ?? "1",
    rateCeilingOnly: order?.rateCeilingOnly ?? false,
    requiresItemisation: order?.requiresItemisation ?? false,
    singleShipment: order?.singleShipment ?? false,
    extras: order?.extras ?? ["detention"],
    refs: order?.refs.join(", ") ?? "",
    lines: order?.lines.map((l) => ({ no: l.no, description: l.description, unit: l.unit ?? "", rate: l.rate ?? "", maxQty: l.maxQty ?? "", maxAmount: l.maxAmount ?? "" })) ?? [BLANK],
    issued_on: terms("issued_on") || (order ? "" : today),
    buyer_name: terms("buyer_name"),
    buyer_email: terms("buyer_email"),
    payment_terms: order ? terms("payment_terms") : "Net 30",
    freight_terms: terms("freight_terms"),
    ship_via: terms("ship_via"),
    vendor_contact: terms("vendor_contact"),
    ship_from: terms("ship_from"),
    ship_to: terms("ship_to"),
    description: terms("description"),
    notes: terms("notes"),
    reason: "",
  };
}

type Form = ReturnType<typeof initial>;

function Section({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <fieldset className="panel p-4 sm:p-5">
      <legend className="sr-only">{title}</legend>
      <h2 className="text-section font-bold">{title}</h2>
      {hint && <p className="mt-0.5 text-meta text-slate">{hint}</p>}
      <div className="mt-3">{children}</div>
    </fieldset>
  );
}

function Editor({ order }: { order?: PurchaseOrder }) {
  const { vendors, nextPo, send } = useStore();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [form, setForm] = useState<Form>(() => initial(order, nextPo, params.get("vendor") ?? ""));
  const [saving, setSaving] = useState(false);
  const set = <K extends keyof Form>(key: K, value: Form[K]) => setForm((f) => ({ ...f, [key]: value }));
  const setLine = (index: number, change: Partial<LineForm>) =>
    set("lines", form.lines.map((l, i) => (i === index ? { ...l, ...change } : l)));

  const field = (key: keyof Form, label: string, props: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <label className="block text-body">
      <span className="mb-1 block font-medium">
        {label}
        {props.required && <span className="text-stop"> *</span>}
      </span>
      <input className="input w-full" value={String(form[key])} onChange={(e) => set(key, e.target.value as never)} {...props} />
    </label>
  );
  const toggle = (key: "rateCeilingOnly" | "requiresItemisation" | "singleShipment", label: string) => (
    <label className="flex items-center gap-2 text-body">
      <input type="checkbox" className="size-4 accent-interstate" checked={form[key]} onChange={(e) => set(key, e.target.checked)} />
      {label}
    </label>
  );

  return (
    <form
      className="mx-auto max-w-4xl space-y-3 px-3 py-4 sm:px-5"
      onSubmit={async (e) => {
        e.preventDefault();
        setSaving(true);
        const body = { ...form, refs: form.refs.split(",").map((r) => r.trim()).filter(Boolean) };
        const saved = await send(
          order ? `/api/pos/${order.po}` : "/api/pos",
          body,
          order ? `${order.po} saved` : `${form.po} created`,
          order ? "PUT" : "POST",
        );
        setSaving(false);
        // The form leaves the history, so Back never reopens a saved form.
        if (!saved) return;
        if (order && previousPage() === order.po) navigate(-1);
        else navigate(`/purchase-orders/${saved.po}`, { replace: true });
      }}
    >
      <div className="flex flex-wrap items-center gap-3">
        <Back to={order ? `/purchase-orders/${order.po}` : "/purchase-orders"} label={order ? order.po : "Purchase orders"} />
        <h1 className="text-title font-bold">{order ? `Edit ${order.po}` : "New purchase order"}</h1>
      </div>

      <Section title="Order">
        <div className="grid gap-3 sm:grid-cols-3">
          {field("po", "PO number", { required: true, disabled: Boolean(order) })}
          <div>
            {field("vendor", "Vendor", { required: true, list: "vendors" })}
            <datalist id="vendors">
              {vendors.map((v) => (
                <option key={v} value={v} />
              ))}
            </datalist>
          </div>
          {field("approved", "Approved amount", { required: true, inputMode: "decimal" })}
          {field("issued_on", "Issue date", { type: "date" })}
          {field("validFrom", "Valid from", { type: "date" })}
          {field("validTill", "Expiry date", { type: "date" })}
          {field("currency", "Currency", { maxLength: 3 })}
          <label className="block text-body">
            <span className="mb-1 block font-medium">Compare amounts</span>
            <select className="input w-full" value={form.basis} onChange={(e) => set("basis", e.target.value as "net" | "gross")}>
              <option value="net">Before tax</option>
              <option value="gross">Including tax</option>
            </select>
          </label>
          {order && (
            <label className="block text-body">
              <span className="mb-1 block font-medium">Status</span>
              <select className="input w-full" value={form.status} onChange={(e) => set("status", e.target.value as Form["status"])}>
                <option value="open">Open</option>
                <option value="closed">Closed</option>
                <option value="cancelled">Cancelled</option>
              </select>
            </label>
          )}
        </div>
      </Section>

      <Section title="Agreed services" hint="Each invoice line is matched against these, and its rate checked.">
        <div className="space-y-2">
          {form.lines.map((line, index) => (
            <div key={index} className="grid grid-cols-2 gap-2 border-b border-rule pb-2 sm:grid-cols-[minmax(0,2fr)_80px_100px_80px_110px_36px] sm:border-0 sm:pb-0">
              {(
                [
                  ["description", "Service", "col-span-2 sm:col-span-1"],
                  ["unit", "Unit", ""],
                  ["rate", "Rate", ""],
                  ["maxQty", "Max qty", ""],
                  ["maxAmount", "Max amount", ""],
                ] as const
              ).map(([key, label, span]) => (
                <label key={key} className={`block text-meta text-slate ${span}`}>
                  <span className={index ? "sm:sr-only" : ""}>{label}</span>
                  <input className="input w-full text-ink" value={line[key]} onChange={(e) => setLine(index, { [key]: e.target.value })} />
                </label>
              ))}
              <button
                type="button"
                className="btn size-9 self-end px-0"
                aria-label={`Remove line ${index + 1}`}
                onClick={() => set("lines", form.lines.filter((_, i) => i !== index))}
              >
                <Trash2 size={14} aria-hidden />
              </button>
            </div>
          ))}
        </div>
        <button type="button" className="btn btn-sm mt-3" onClick={() => set("lines", [...form.lines, BLANK])}>
          <Plus size={14} aria-hidden /> Add a line
        </button>
      </Section>

      <Section title="Rules" hint="What an invoice may do without a person looking at it.">
        <div className="grid gap-3 sm:grid-cols-3">
          {field("rateThreshold", "Rate tolerance (%)", { inputMode: "decimal" })}
          {field("tolerancePct", "Over-run allowed (%)", { inputMode: "decimal" })}
          {field("toleranceCap", "Over-run cap (amount)", { inputMode: "decimal" })}
        </div>
        <div className="mt-3 flex flex-wrap gap-x-6 gap-y-2">
          {toggle("rateCeilingOnly", "Billing below the rate is fine")}
          {toggle("requiresItemisation", "Invoices must be itemised")}
          {toggle("singleShipment", "One shipment only")}
        </div>
        <p className="mb-1.5 mt-4 text-body font-medium">Extra charges allowed</p>
        <div className="flex flex-wrap gap-2">
          {EXTRAS.map((extra) => {
            const on = form.extras.includes(extra);
            return (
              <button
                type="button"
                key={extra}
                aria-pressed={on}
                onClick={() => set("extras", on ? form.extras.filter((x) => x !== extra) : [...form.extras, extra])}
                className={`rounded-full border px-3 py-1 text-meta transition-colors pointer-coarse:py-3 ${on ? "border-interstate bg-interstate-tint font-medium" : "border-edge hover:bg-dock"}`}
              >
                {extra === "tonu" ? "TONU" : extra[0].toUpperCase() + extra.slice(1).replaceAll("_", " ")}
              </button>
            );
          })}
        </div>
      </Section>

      <Section title="Shipping and terms">
        <div className="grid gap-3 sm:grid-cols-2">
          {field("vendor_contact", "Vendor contact")}
          {field("ship_via", "Ship via (road, rail, ocean, air)")}
          {field("buyer_name", "Buyer contact")}
          {field("buyer_email", "Buyer email", { type: "email" })}
          {field("ship_from", "Ship from")}
          {field("ship_to", "Ship to")}
          {field("payment_terms", "Payment terms")}
          {field("freight_terms", "Freight terms (prepaid, collect)")}
          {field("refs", "Shipment references, comma separated")}
          {field("description", "Short description")}
        </div>
        <label className="mt-3 block text-body">
          <span className="mb-1 block font-medium">Notes and special conditions</span>
          <textarea className="w-full rounded-control border border-edge px-3 py-2" rows={3} value={form.notes} onChange={(e) => set("notes", e.target.value)} />
        </label>
      </Section>

      <div className="panel flex flex-wrap items-end justify-between gap-3 p-4">
        {order ? <div className="min-w-64 flex-1">{field("reason", "Why is it changing?", { required: true, maxLength: 60 })}</div> : <span />}
        <button className="btn btn-primary" disabled={saving}>
          {order ? "Save changes" : "Create purchase order"}
        </button>
      </div>
      {order && <p className="text-meta text-slate">Past decisions stay as they were. Use “Check again” on an invoice to apply the new values to it.</p>}
    </form>
  );
}

export function PoForm() {
  const { po } = useParams();
  const { pos, loaded } = useStore();
  if (!loaded) return <p className="p-5">Loading</p>;
  const order = pos.find((p) => p.po === po);
  if (po && !order)
    return (
      <p className="p-5">
        No purchase order {po}. <Link to="/purchase-orders" className="text-interstate underline">All purchase orders</Link>
      </p>
    );
  return <Editor key={po ?? "new"} order={order} />;
}
