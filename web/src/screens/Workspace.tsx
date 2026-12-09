import { ChevronLeft, ChevronRight, ClipboardCopy, Columns2, Play, Plus, RotateCcw, ScrollText } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { DocumentView } from "../components/DocumentView";
import { PoCovers } from "../components/PoCovers";
import { WhyThisPo } from "../components/PoPanels";
import { DeleteButton } from "../components/DeleteButton";
import { ReasonButton } from "../components/ReasonButton";
import { PayButton } from "../components/PayButton";
import { typing } from "../components/Shell";
import { STATUS, StatusPill } from "../components/StatusPill";
import { shownStatus } from "../filters";
import { money, unsaid, when } from "../format";
import { Back, rememberedList } from "../nav";
import { useStore } from "../store";
import type { Invoice, Line } from "../types";

const APPROVE_REASONS = ["Buyer approved the over-run", "Charge is agreed in the contract", "Checked against the load file"];
const REJECT_REASONS = ["Amount is wrong", "Charge was not agreed", "Not our shipment", "Ask vendor to resend"];
const PO_REASONS = ["Booked on this load", "Buyer confirmed the PO", "Vendor confirmed the PO"];

const ON_PO: Record<NonNullable<Line["onPo"]>, { word: string; tone: string }> = {
  matched: { word: "On PO", tone: "text-ok" },
  type_allowed: { word: "Allowed extra", tone: "text-ok" },
  uncovered: { word: "Not on PO", tone: "text-need" },
  unverified: { word: "Could not confirm", tone: "text-need" },
};

/** The values the system was unsure of, editable, with one button to confirm them. */
function ConfirmValues({ invoice }: { invoice: Invoice }) {
  const { send } = useStore();
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(invoice.fields.map((f) => [f.name, f.raw ?? ""])),
  );
  const [busy, setBusy] = useState(false);
  return (
    <form
      className="panel p-4"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        await send(`/api/invoices/${invoice.id}/confirm`, { values, reason: "Checked against the page" }, "Values confirmed. Checking again.");
        setBusy(false);
      }}
    >
      <h2 className="text-section font-bold">Confirm the values</h2>
      <p className="mt-0.5 text-meta text-slate">Compare with the page. Highlighted ones were hard to read.</p>
      <div className="mt-3 space-y-2">
        {invoice.fields.map((field) => (
          <label key={field.name} className="grid grid-cols-[112px_minmax(0,1fr)] items-center gap-2 text-body">
            <span className="text-slate">{field.label}</span>
            <input
              value={values[field.name] ?? ""}
              onChange={(e) => setValues({ ...values, [field.name]: e.target.value })}
              className={`input ${field.check ? "border-need bg-need-tint" : ""}`}
            />
          </label>
        ))}
      </div>
      <button className="btn btn-primary mt-3 w-full" disabled={busy}>
        Confirm and check again
      </button>
    </form>
  );
}

function ChoosePo({ invoice }: { invoice: Invoice }) {
  const { pos, send } = useStore();
  const [po, setPo] = useState("");
  const choose = (number: string, reason: string) =>
    send(`/api/invoices/${invoice.id}/choose-po`, { po: number, reason }, `${number} chosen. Checking again.`);
  if (invoice.candidates.length)
    return (
      <div role="group" aria-label="Which PO is it?" className="flex w-full flex-wrap items-center gap-2">
        <span className="text-body text-slate">Which PO is it?</span>
        {invoice.candidates.map((c) => (
          <ReasonButton key={c} label={`Use ${c}`} reasons={PO_REASONS} onChoose={(r) => choose(c, r)} />
        ))}
      </div>
    );
  const theirs = pos.filter((p) => p.vendor === invoice.vendor);
  if (!theirs.length) return null;
  return (
    <div className="flex w-full flex-wrap items-center gap-2">
      <label className="flex items-center gap-2 text-body">
        <span className="text-slate">{invoice.po ? "Use another PO" : "PO"}</span>
        <select className="input w-40" value={po} onChange={(e) => setPo(e.target.value)}>
          <option value="">Choose</option>
          {theirs.map((p) => (
            <option key={p.po} value={p.po}>
              {p.po} ({money(p.available)} left)
            </option>
          ))}
        </select>
      </label>
      {po && <ReasonButton label={`Use ${po}`} reasons={PO_REASONS} onChoose={(r) => choose(po, r)} />}
    </div>
  );
}

function SameVendor({ invoice }: { invoice: Invoice }) {
  const { pos, send } = useStore();
  const [picked, setPicked] = useState<string | null>(null);
  const vendor = picked ?? invoice.vendorGuess ?? "";
  const vendors = [...new Set(pos.map((p) => p.vendor))].sort();
  return (
    <div className="flex w-full flex-wrap items-center gap-2">
      <label className="flex items-center gap-2 text-body">
        <span className="text-slate">Same company as</span>
        <select className="input w-56" value={vendor} onChange={(e) => setPicked(e.target.value)}>
          <option value="">Choose</option>
          {vendors.map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
      </label>
      {vendor && (
        <ReasonButton
          label="Confirm"
          reasons={["Short name or logo", "Trading name", "Checked with the vendor"]}
          onChoose={(reason) => send(`/api/invoices/${invoice.id}/same-vendor`, { vendor, reason }, "Saved. Checking again.")}
        />
      )}
    </div>
  );
}

const TAX_REJECT_REASONS = ["Tax charged that we do not owe", "Tax missing", "Wrong tax rate", "Tax included but not stated"];

/** Held for tax: set the amount before tax for the PO check, or accept the tax as shown. */
function TaxDecision({ invoice }: { invoice: Invoice }) {
  const { send } = useStore();
  const url = `/api/invoices/${invoice.id}`;
  const [amount, setAmount] = useState(invoice.beforeTax ?? invoice.amount ?? "");
  return (
    <div className="w-full rounded-control bg-dock p-3">
      <h3 className="text-body font-semibold">Tax</h3>
      <p className="mt-0.5 text-meta text-slate">
        Total {money(invoice.amount)}
        {invoice.tax ? `, sales tax read ${money(invoice.tax)}` : ", no sales tax read"}.{" "}
        <Link to="/tax-rules" className="text-interstate underline underline-offset-2">
          Tax rules
        </Link>
      </p>
      <div className="mt-2 flex flex-wrap items-end gap-2">
        <label className="text-body">
          <span className="block text-slate">Amount before tax, compared with the PO</span>
          <input className="input mt-1 w-40" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </label>
        <ReasonButton
          label="Use this amount"
          reasons={["The prices include tax", "Vendor confirmed the amount", "Worked out from the page"]}
          onChoose={(reason) => send(`${url}/tax-amount`, { amount, reason }, "Amount saved. Checking again.")}
        />
        <ReasonButton
          label="Accept the tax as shown"
          reasons={["Taxable in this state", "Not taxable: none is due", "Use tax will be accrued"]}
          onChoose={(reason) => send(`${url}/tax-accept`, { reason }, "Tax accepted. Checking again.")}
        />
      </div>
    </div>
  );
}

function DecisionCard({ invoice }: { invoice: Invoice }) {
  const { send, notify } = useStore();
  const { Icon, tone } = STATUS[shownStatus(invoice)];
  const busy = invoice.status === "processing";
  const url = `/api/invoices/${invoice.id}`;
  const needsPo = invoice.rules.some((r) => r.id.startsWith("PO_NOT") || r.id === "VENDOR_UNKNOWN");
  const taxHeld = invoice.status === "exception" && invoice.rules.some((r) => r.id.startsWith("TAX_"));
  const rejectReasons = taxHeld ? [...TAX_REJECT_REASONS, ...REJECT_REASONS] : REJECT_REASONS;
  // Say each thing once: what the headline says is not repeated underneath.
  const more = invoice.rules.filter((r) => unsaid(`${r.text}.`, invoice.headline));
  const why = unsaid(invoice.why, invoice.headline, ...more.map((r) => r.text));
  const suggested = invoice.vendorNote ? null : invoice.suggested;

  return (
    <section aria-labelledby="decision" className="panel">
      <AnimatePresence mode="wait" initial={false}>
        <motion.div key={busy ? "busy" : invoice.headline} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>
          <div className={`flex items-start gap-2.5 rounded-t-[9px] px-4 py-3 ${tone}`}>
            <Icon size={20} strokeWidth={2} className={`mt-0.5 shrink-0 ${busy ? "animate-spin" : ""}`} aria-hidden />
            <h2 id="decision" className="text-title font-bold leading-snug">
              {busy ? "Checking this invoice" : invoice.headline}
            </h2>
          </div>
          <div className="space-y-2 px-4 py-3 empty:hidden">
            {busy ? (
              <p>The decision appears when the checks finish.</p>
            ) : (
              <>
                {why && <p className="break-words">{why}</p>}
                {more.length > 0 && (
                  <ul className="list-disc space-y-1 pl-5">
                    {more.map((rule) => (
                      <li key={rule.id + rule.text}>{rule.text}</li>
                    ))}
                  </ul>
                )}
                {suggested && <p className="text-slate">{suggested}</p>}
              </>
            )}
          </div>
        </motion.div>
      </AnimatePresence>

      <div className="flex flex-wrap gap-2 px-4 pb-3 empty:hidden">
        {taxHeld && <TaxDecision key={invoice.id} invoice={invoice} />}
        {invoice.status === "exception" && <ChoosePo invoice={invoice} />}
        {invoice.status === "exception" && invoice.rules.some((r) => r.id === "VENDOR_UNKNOWN") && <SameVendor invoice={invoice} />}
        {(invoice.status === "ready" || invoice.status === "failed") && (
          <button className="btn btn-primary" onClick={() => send("/api/invoices/process", { ids: [invoice.id] })}>
            <Play size={15} aria-hidden /> {invoice.status === "failed" ? "Try again" : "Process"}
          </button>
        )}
        {invoice.status === "exception" && invoice.po && (
          <ReasonButton primary shortcut="a" label="Approve" reasons={APPROVE_REASONS} onChoose={(reason) => send(`${url}/approve`, { reason }, "Approved")} />
        )}
        {(invoice.status === "exception" || invoice.status === "review" || invoice.status === "failed") && (
          <ReasonButton shortcut="r" label="Reject" reasons={rejectReasons} onChoose={(reason) => send(`${url}/reject`, { reason }, "Rejected")} />
        )}
        {invoice.status === "exception" && needsPo && (
          <Link className="btn" to={`/purchase-orders/new?vendor=${encodeURIComponent(invoice.vendor)}`}>
            <Plus size={15} aria-hidden /> Add a PO
          </Link>
        )}
        {invoice.status === "approved" && !invoice.paidAt && (
          <>
            <PayButton invoice={invoice} />
            <ReasonButton label="Reverse approval" reasons={["Approved in error", "Amount disputed", "Duplicate found later"]} onChoose={(reason) => send(`${url}/reverse`, { reason }, "Approval reversed")} />
          </>
        )}
        {invoice.status === "rejected" && (
          <ReasonButton label="Reopen" reasons={[...(invoice.rules?.some((r) => r.id === "MISSING_SIGNATURE") ? ["I can see the signature or stamp"] : []), "Rejected in error", "Vendor explained it"]} onChoose={(reason) => send(`${url}/reopen`, { reason }, "Reopened")} />
        )}
        {!busy && !invoice.paidAt && <DeleteButton invoice={invoice} />}
        {invoice.group && (
          <Link to={`/duplicates/${invoice.group}`} className={`btn ${invoice.status === "held" ? "btn-primary" : ""}`}>
            <Columns2 size={15} aria-hidden />
            {invoice.status === "held" ? "Compare side by side" : "See the look-alike"}
          </Link>
        )}
      </div>

      {invoice.status === "approved" && invoice.approvedAt && (
        <p className="px-4 pb-3 text-body text-slate">
          Approved {when(invoice.approvedAt)} by {invoice.approvedBy}. {invoice.paidAt ? `Paid ${when(invoice.paidAt)}.` : "Not yet paid."}
        </p>
      )}
      {invoice.status === "held" && <p className="px-4 pb-3 text-body text-slate">It cannot be approved until group {invoice.group} is settled.</p>}

      {invoice.vendorNote && (
        <div className="mx-4 mb-3 rounded-control bg-dock p-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-body font-semibold">Message to vendor</h3>
            <button
              className="btn btn-sm"
              onClick={() =>
                navigator.clipboard.writeText(invoice.vendorNote!).then(
                  () => notify("Message copied"),
                  () => notify("Could not copy. Select the message and copy it.", true),
                )
              }
            >
              <ClipboardCopy size={14} aria-hidden /> Copy
            </button>
          </div>
          <blockquote className="mt-1 text-body">{invoice.vendorNote}</blockquote>
        </div>
      )}

      {/* Tools for looking into it, kept apart from the decisions above. */}
      <div className="flex flex-wrap gap-2 border-t border-rule px-4 py-3">
        {invoice.status === "exception" && (
          <button className="btn btn-sm" onClick={() => send(`${url}/recheck`, {}, "Checking again")}>
            <RotateCcw size={14} aria-hidden /> Check again
          </button>
        )}
        <a href={`/invoices/${invoice.id}/logs`} target="_blank" rel="noopener" className="btn btn-sm">
          <ScrollText size={14} aria-hidden /> Open logs
        </a>
      </div>
    </section>
  );
}

export function Workspace() {
  const { id } = useParams();
  const { invoices, loaded } = useStore();
  const navigate = useNavigate();
  const invoice = invoices.find((i) => i.id === id);
  // The arrows walk the list this invoice was opened from.
  const remembered = rememberedList();
  const list = id && remembered.includes(id) ? remembered.flatMap((x) => invoices.find((i) => i.id === x) ?? []) : invoices;
  const index = list.findIndex((i) => i.id === id);
  const previous = list[index - 1];
  const next = list[index + 1];
  // Replace, so that Back still returns to the list and not to the last invoice.
  const open = (other: Invoice) => navigate(`/invoices/${other.id}`, { replace: true });

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (typing(event.target) || event.metaKey || event.ctrlKey) return;
      const other = { j: next, k: previous }[event.key.toLowerCase()];
      if (other) open(other);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  if (!invoice)
    return (
      <div className="p-5">
        <h1 className="text-title font-bold">{loaded ? "That invoice is not here" : "Loading"}</h1>
        <div className="mt-3">
          <Back to="/" label="Inbox" />
        </div>
      </div>
    );

  const settled = invoice.status !== "processing";

  return (
    <div className="px-3 py-4 sm:px-5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Back to="/" label="Inbox" />
        <h1 className="min-w-0 truncate text-title font-bold">
          {invoice.vendor} {invoice.number ?? ""}
        </h1>
        <span className="money font-display text-title">{invoice.amount ? money(invoice.amount) : ""}</span>
        <StatusPill status={shownStatus(invoice)} />
        <div className="ml-auto flex items-center gap-1">
          {list.length > 1 && (
            <span className="money mr-1 text-meta text-slate">
              {index + 1} of {list.length}
            </span>
          )}
          <button className="btn btn-sm px-2" aria-label="Previous invoice (K)" disabled={!previous} onClick={() => open(previous!)}>
            <ChevronLeft size={15} aria-hidden />
          </button>
          <button className="btn btn-sm px-2" aria-label="Next invoice (J)" disabled={!next} onClick={() => open(next!)}>
            <ChevronRight size={15} aria-hidden />
          </button>
        </div>
      </div>

      <div key={invoice.id} className="mt-3 grid items-start gap-3 lg:grid-cols-[minmax(0,1fr)_440px]">
        <section aria-label="Invoice page" className="min-w-0 max-lg:order-2">
          <DocumentView invoice={invoice} />
        </section>

        <div className="min-w-0 space-y-3 max-lg:order-1">
          <DecisionCard invoice={invoice} />
          {invoice.status === "review" && <ConfirmValues key={invoice.id} invoice={invoice} />}
          {settled &&
            (invoice.po ? [invoice.po] : invoice.candidates).map((po) => (
              <PoCovers key={po} po={po} from={invoice.id} balance={invoice.balance?.po === po ? invoice.balance : null} />
            ))}
          {settled && invoice.allocation.length > 0 && (
            <WhyThisPo allocation={invoice.allocation} chosen={invoice.po} byPerson={invoice.poMethod === "confirmed"} from={invoice.id} />
          )}

          {/* Everything read off the page, in one place. */}
          {(invoice.lines.length > 0 || (invoice.status !== "review" && invoice.fields.length > 0)) && (
            <section aria-labelledby="read" className="panel p-4">
              <h2 id="read" className="text-section font-bold">
                Read from the invoice
              </h2>
              {invoice.status !== "review" && invoice.fields.length > 0 && (
                <>
                  <p className="mt-2 flex justify-between border-b border-edge pb-1 text-meta text-slate">
                    <span>Details</span>
                    <span>Confidence</span>
                  </p>
                  <dl className="text-body">
                    {invoice.fields.map((field) => (
                      <div key={field.key} className="grid grid-cols-[132px_minmax(0,1fr)_auto] items-center gap-2 border-b border-rule py-1.5 last:border-b-0">
                        <dt className="text-slate">{field.label}</dt>
                        <dd className="money truncate font-medium">{field.value ?? <span className="font-normal text-slate">Not on the page</span>}</dd>
                        <dd className="money text-meta text-slate">{field.value && field.confidence ? `${field.confidence}%` : ""}</dd>
                      </div>
                    ))}
                  </dl>
                </>
              )}
              {invoice.lines.length > 0 && (
                <>
                  <p className="mt-4 flex justify-between border-b border-edge pb-1 text-meta text-slate">
                    <span>Charges</span>
                    <span>Amount</span>
                  </p>
                  <ul className="divide-y divide-rule">
                    {invoice.lines.map((line, i) => (
                      <li key={i} className="flex items-start justify-between gap-3 py-2 text-body">
                        <span className="min-w-0">
                          <span className="block">{line.description}</span>
                          <span className="block text-meta text-slate first-letter:uppercase">{line.type.replaceAll("_", " ")}</span>
                        </span>
                        <span className="shrink-0 text-right">
                          <span className="money block font-medium">{money(line.amount)}</span>
                          {line.onPo && <span className={`text-meta ${ON_PO[line.onPo].tone}`}>{ON_PO[line.onPo].word}</span>}
                        </span>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
