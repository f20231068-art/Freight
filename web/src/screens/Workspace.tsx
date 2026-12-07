import { ArrowLeft, ChevronLeft, ChevronRight, ClipboardCopy, Columns2, Play } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { InvoicePage } from "../components/InvoicePage";
import { PoCovers } from "../components/PoCovers";
import { PoBalance, WhyThisPo } from "../components/PoPanels";
import { ReasonButton } from "../components/ReasonButton";
import { RouteLine } from "../components/RouteLine";
import { typing } from "../components/Shell";
import { STATUS, StatusPill } from "../components/StatusPill";
import { money } from "../format";
import { useStore } from "../store";
import type { Invoice, Line } from "../types";

const APPROVE_REASONS = ["Buyer approved the over-run", "Charge is agreed in the contract", "Checked against the load file"];
const REJECT_REASONS = ["Amount is wrong", "Charge was not agreed", "Not our shipment", "Ask vendor to resend"];
const PO_REASONS = ["Booked on this load", "Buyer confirmed the PO", "Vendor confirmed the PO"];
const PO_STAGE = 10;

const ON_PO: Record<NonNullable<Line["onPo"]>, { word: string; tone: string }> = {
  matched: { word: "On PO", tone: "text-ok" },
  type_allowed: { word: "Allowed extra", tone: "text-ok" },
  uncovered: { word: "Not on PO", tone: "text-need" },
  unverified: { word: "Could not confirm", tone: "text-need" },
};

function DecisionCard({ invoice }: { invoice: Invoice }) {
  const { decide, run, notify } = useStore();
  const { Icon, tone } = STATUS[invoice.status];
  const busy = invoice.status === "processing";

  const settle = (status: "approved" | "rejected", headline: string, reason: string) =>
    decide(
      invoice.id,
      {
        status,
        headline,
        why: `Priya: ${reason}.`,
        suggested: null,
        reason,
        rules: [],
        approvedAt: status === "approved" ? new Date().toISOString() : null,
        approvedBy: status === "approved" ? "Priya" : null,
      },
      `${headline}: ${invoice.number ?? invoice.file}`,
    );

  return (
    <section aria-labelledby="decision" className="panel">
      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={busy ? "busy" : invoice.headline}
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0 }}
        >
          <div className={`flex items-start gap-2.5 rounded-t-[9px] px-4 py-3 ${tone}`}>
            <Icon size={20} strokeWidth={2} className={`mt-0.5 shrink-0 ${busy ? "animate-spin" : ""}`} aria-hidden />
            <h2 id="decision" className="text-[20px] font-bold leading-snug">
              {busy ? "Checking this invoice" : invoice.headline}
            </h2>
          </div>
          <div className="space-y-3 px-4 py-3">
            <p>{busy ? "Each stop on the route is a check. The decision appears when they finish." : invoice.why}</p>
            {!busy && invoice.suggested && <p className="text-slate">{invoice.suggested}</p>}
            {!busy && invoice.rules.length > 0 && (
              <ul className="space-y-1 border-t border-rule pt-2.5">
                {invoice.rules.map((rule) => (
                  <li key={rule.id} className="flex items-baseline justify-between gap-3 text-[13px]">
                    <span>{rule.text}</span>
                    <span className="shrink-0 text-[11px] text-slate">{rule.id}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </motion.div>
      </AnimatePresence>

      <div className="flex flex-wrap gap-2 px-4 pb-4 empty:hidden">
        {invoice.status === "ready" && invoice.outcome && (
          <button className="btn btn-primary" onClick={() => run(invoice.id, invoice.outcome!, 1)}>
            <Play size={15} aria-hidden /> Process
          </button>
        )}
        {invoice.status === "exception" && invoice.candidates?.length
          ? invoice.candidates.map((po) => (
              <ReasonButton
                key={po}
                label={`Use ${po}`}
                reasons={PO_REASONS}
                onChoose={(reason) => {
                  const outcome = invoice.outcomes![po];
                  const why = `${outcome.why} Priya chose the PO: ${reason.toLowerCase()}.`;
                  run(invoice.id, { ...outcome, why, by: "Priya" }, PO_STAGE);
                }}
              />
            ))
          : invoice.status === "exception" && (
              <>
                <ReasonButton primary shortcut="a" label="Approve over-run" reasons={APPROVE_REASONS} onChoose={(r) => settle("approved", "Approved", r)} />
                <ReasonButton shortcut="r" label="Reject" reasons={REJECT_REASONS} onChoose={(r) => settle("rejected", "Rejected", r)} />
              </>
            )}
        {invoice.group && (
          <Link to={`/duplicates/${invoice.group}`} className={`btn ${invoice.status === "held" ? "btn-primary" : ""}`}>
            <Columns2 size={15} aria-hidden />
            {invoice.status === "held" ? "Compare side by side" : "See the look-alike"}
          </Link>
        )}
        {invoice.vendorNote && (
          <button
            className="btn"
            onClick={() =>
              navigator.clipboard.writeText(invoice.vendorNote!).then(
                () => notify("Note copied"),
                () => notify("Could not copy. Select the note and copy it."),
              )
            }
          >
            <ClipboardCopy size={15} aria-hidden /> Copy note
          </button>
        )}
      </div>

      {invoice.vendorNote && (
        <blockquote className="mx-4 mb-4 rounded-control bg-dock p-3 text-[13px]">{invoice.vendorNote}</blockquote>
      )}
      {invoice.status === "review" && (
        <p className="px-4 pb-4 text-[12px] text-slate">Correcting values and re-running arrives with the processing service.</p>
      )}
      {invoice.status === "held" && (
        <p className="px-4 pb-4 text-[12px] text-slate">
          Held in group {invoice.group}. It cannot be approved from here.
        </p>
      )}
    </section>
  );
}

export function Workspace() {
  const { id } = useParams();
  const { invoices } = useStore();
  const navigate = useNavigate();
  const [active, setActive] = useState<string | null>(null);
  const index = invoices.findIndex((i) => i.id === id);
  const invoice = invoices[index];

  // Open with the evidence for the first problem already highlighted.
  useEffect(() => setActive(invoice?.rules[0]?.field ?? null), [id]); // eslint-disable-line

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (typing(event.target) || event.metaKey || event.ctrlKey) return;
      const step = { j: 1, k: -1 }[event.key.toLowerCase()];
      const next = step && invoices[index + step];
      if (next) navigate(`/invoices/${next.id}`);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [index, invoices, navigate]);

  if (!invoice)
    return (
      <div className="p-5">
        <h1 className="text-[20px] font-bold">That invoice is not here</h1>
        <p className="mt-1 text-slate">Uploaded files disappear when the page reloads.</p>
        <Link to="/" className="btn mt-3">
          Back to Inbox
        </Link>
      </div>
    );

  const previous = invoices[index - 1];
  const next = invoices[index + 1];

  return (
    <div className="px-3 py-4 sm:px-5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Link to="/" className="btn btn-sm">
          <ArrowLeft size={14} aria-hidden /> Inbox
        </Link>
        <h1 className="min-w-0 truncate text-[20px] font-bold">
          {invoice.vendor} {invoice.number ?? ""}
        </h1>
        <span className="money font-display text-[20px]">{invoice.amount ? money(invoice.amount) : ""}</span>
        <StatusPill status={invoice.status} />
        <div className="ml-auto flex gap-1">
          <button className="btn btn-sm px-2" aria-label="Previous invoice (K)" disabled={!previous} onClick={() => navigate(`/invoices/${previous.id}`)}>
            <ChevronLeft size={15} aria-hidden />
          </button>
          <button className="btn btn-sm px-2" aria-label="Next invoice (J)" disabled={!next} onClick={() => navigate(`/invoices/${next.id}`)}>
            <ChevronRight size={15} aria-hidden />
          </button>
        </div>
      </div>

      <div key={invoice.id} className="mt-3 grid items-start gap-3 lg:grid-cols-[minmax(0,1fr)_360px] xl:grid-cols-[220px_minmax(0,1fr)_360px]">
        <section aria-label="Route" className="panel p-3 max-lg:order-3 lg:max-xl:col-start-2 lg:max-xl:row-start-2 xl:sticky xl:top-3">
          <h2 className="mb-1 px-1 text-[14px] font-bold">Route</h2>
          <RouteLine stages={invoice.stages} />
        </section>

        <section aria-label="Invoice page" className="min-w-0 max-lg:order-2 lg:max-xl:col-start-1 lg:max-xl:row-span-2 lg:max-xl:row-start-1">
          <InvoicePage invoice={invoice} active={active} onPick={setActive} />
        </section>

        <div className="min-w-0 space-y-3 max-lg:order-1 lg:max-xl:col-start-2 lg:max-xl:row-start-1">
          <DecisionCard invoice={invoice} />
          {invoice.status !== "processing" &&
            (invoice.po ? [invoice.po] : (invoice.candidates ?? [])).map((po) => (
              <PoCovers key={po} po={po} from={invoice.id} />
            ))}
          {invoice.allocation.length > 0 && invoice.status !== "processing" && (
            <WhyThisPo allocation={invoice.allocation} chosen={invoice.po} byPerson={Boolean(invoice.candidates)} from={invoice.id} />
          )}
          {invoice.balance && invoice.status !== "processing" && <PoBalance balance={invoice.balance} from={invoice.id} />}

          {invoice.fields.length > 0 && (
            <section aria-labelledby="values" className="panel p-4">
              <h2 id="values" className="text-[14px] font-bold">
                Values read
              </h2>
              <ul className="mt-1.5">
                {invoice.fields.map((field) => (
                  <li key={field.key}>
                    <button
                      onClick={() => setActive(field.key)}
                      aria-pressed={active === field.key}
                      className={`grid w-full grid-cols-[110px_minmax(0,1fr)_auto] items-center gap-2 rounded-control border px-2 py-1.5 text-left text-[13px] transition-colors pointer-coarse:py-3 ${
                        field.check ? "border-need bg-need-tint" : active === field.key ? "border-interstate bg-interstate-tint" : "border-transparent hover:bg-dock"
                      }`}
                    >
                      <span className="text-slate">{field.label}</span>
                      <span className="money truncate font-medium">{field.value ?? <span className="font-normal text-slate">Not on the page</span>}</span>
                      <span className="money text-[12px] text-slate">
                        {field.check ? <span className="font-semibold text-need">Check, {field.confidence}%</span> : field.confidence ? `${field.confidence}%` : ""}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {invoice.lines.length > 0 && (
            <section aria-labelledby="charges" className="panel p-4">
              <h2 id="charges" className="text-[14px] font-bold">
                Charges
              </h2>
              <ul className="mt-1.5 divide-y divide-rule">
                {invoice.lines.map((line) => (
                  <li key={line.description} className="flex items-start justify-between gap-3 py-2 text-[13px]">
                    <span className="min-w-0">
                      <span className="block">{line.description}</span>
                      <span className="text-[12px] text-slate">{line.type.replaceAll("_", " ")}</span>
                    </span>
                    <span className="shrink-0 text-right">
                      <span className="money block font-medium">{money(line.amount)}</span>
                      {line.onPo && <span className={`text-[12px] ${ON_PO[line.onPo].tone}`}>{ON_PO[line.onPo].word}</span>}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
