import { ChevronRight, Play, Search } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { typing } from "../components/Shell";
import { MailStatus } from "../components/MailStatus";
import { PoLink } from "../components/PoLink";
import { StatusPill } from "../components/StatusPill";
import { shownStatus, useFilters } from "../filters";
import { money, sumMoney, when } from "../format";
import { useRememberList, useView } from "../nav";
import { useStore } from "../store";
import type { Invoice, Status } from "../types";

type Queue = "inbox" | "review" | "exceptions" | "all";

const NEEDS_YOU: Status[] = ["review", "exception", "held", "failed"];
const CLOSED: Status[] = ["approved", "rejected", "duplicate", "superseded"];

const QUEUES: Record<Queue, { title: string; only?: Status[]; empty: string }> = {
  inbox: { title: "Inbox", empty: "Nothing here yet. Upload or email a PDF invoice to start." },
  review: { title: "Data review", only: ["review"], empty: "Nothing waiting. Every value was read clearly." },
  exceptions: { title: "Exceptions", only: ["exception"], empty: "Nothing waiting. No invoice has broken a rule." },
  all: { title: "All invoices", empty: "No invoices yet." },
};

const VIEWS: { key: string; label: string; match: (s: Status) => boolean }[] = [
  { key: "all", label: "All", match: () => true },
  { key: "needs", label: "Needs you", match: (s) => NEEDS_YOU.includes(s) },
  { key: "ready", label: "Ready", match: (s) => s === "ready" || s === "processing" },
  { key: "done", label: "Done", match: (s) => CLOSED.includes(s) },
  { key: "paid", label: "Paid", match: (s) => s === "paid" },
];

const GRID =
  "xl:grid xl:grid-cols-[24px_116px_minmax(108px,1.3fr)_92px_92px_88px_144px_minmax(108px,1.4fr)_104px] xl:items-center xl:gap-x-2.5";

export function matches(invoice: Invoice, query: string) {
  const text = [invoice.vendor, invoice.number, invoice.po, invoice.amount, invoice.file, money(invoice.amount)]
    .join(" ")
    .toLowerCase();
  return text.includes(query.trim().toLowerCase());
}

function Progress({ invoice }: { invoice: Invoice }) {
  const done = invoice.stages.filter((s) => s.state === "done").length;
  return (
    <span className="mt-1 block h-0.5 w-full max-w-32 overflow-hidden rounded-full bg-rule">
      <span
        className="block h-full bg-interstate transition-[width] duration-300 ease-out"
        style={{ width: `${(done / invoice.stages.length) * 100}%` }}
      />
    </span>
  );
}

export function Inbox({ queue }: { queue: Queue }) {
  const { invoices: everything, send, loaded } = useStore();
  const filter = useFilters();
  const invoices = everything.filter(filter.invoice);
  const [params] = useSearchParams();
  const [view, setView] = useView("all");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [cursor, setCursor] = useState(-1);
  const navigate = useNavigate();
  const { title, only, empty } = QUEUES[queue];
  const query = params.get("q") ?? "";

  const inQueue = invoices.filter((i) => !only || only.includes(i.status));
  const active = VIEWS.find((v) => v.key === view)!;
  const rows = inQueue.filter((i) => (queue !== "inbox" || active.match(shownStatus(i))) && matches(i, query));
  useRememberList(rows.map((i) => i.id));
  // A duplicate group is one decision, and only one of its copies can ever be paid.
  const waiting = invoices.filter(
    (i, n) =>
      NEEDS_YOU.includes(i.status) &&
      (!i.group || invoices.findIndex((o) => o.group === i.group && o.status === "held") === n),
  );
  const needing = invoices.filter((i) => NEEDS_YOU.includes(i.status)).length;
  const runnable = invoices.filter((i) => i.status === "ready");
  const picked = rows.filter((i) => selected.has(i.id));
  const pickedReady = picked.filter((i) => i.status === "ready" || i.status === "failed");

  const process = (list: Invoice[]) => {
    setSelected(new Set());
    void send(
      "/api/invoices/process",
      { ids: list.map((i) => i.id) },
      `${list.length} ${list.length === 1 ? "invoice" : "invoices"} sent for processing`,
    );
  };

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (typing(event.target) || event.metaKey || event.ctrlKey || document.querySelector("dialog[open]")) return;
      const key = event.key.toLowerCase();
      if (key !== "j" && key !== "k") return;
      const next = Math.max(0, Math.min(rows.length - 1, cursor + (key === "j" ? 1 : -1)));
      setCursor(next);
      document.getElementById(`open-${rows[next]?.id}`)?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [rows, cursor]);

  const toggle = (id: string) =>
    setSelected((s) => {
      const next = new Set(s);
      if (!next.delete(id)) next.add(id);
      return next;
    });

  return (
    <div className="px-3 py-4 sm:px-5 sm:py-5">
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <div>
          <h1 className="text-page font-bold leading-tight">{title}</h1>
          {queue === "inbox" && (
            <p className="mt-0.5 text-slate">
              {waiting.length ? (
                <>
                  <strong className="money font-semibold text-ink">{needing}</strong> {needing === 1 ? "invoice needs" : "invoices need"} you
                  {needing > waiting.length && `, in ${waiting.length} ${waiting.length === 1 ? "decision" : "decisions"}`}, worth{" "}
                  <strong className="money font-semibold text-ink">{money(sumMoney(waiting.map((i) => i.amount)))}</strong>
                </>
              ) : (
                "Nothing needs you right now."
              )}
            </p>
          )}
        </div>
        {queue === "inbox" && (
          <div className="flex min-w-0 flex-wrap items-center gap-4">
            <MailStatus />
            {runnable.length > 0 && (
              <button className="btn" onClick={() => process(runnable)}>
                <Play size={15} aria-hidden /> Process all ready ({runnable.length})
              </button>
            )}
          </div>
        )}
      </div>

      {queue === "inbox" && (
        <div className="mt-4 flex gap-1 overflow-x-auto" role="group" aria-label="Filter">
          {VIEWS.map((v) => (
            <button
              key={v.key}
              aria-pressed={view === v.key}
              onClick={() => setView(v.key)}
              className={`relative h-8 whitespace-nowrap rounded-control px-3 text-body pointer-coarse:h-11 ${
                view === v.key ? "font-semibold text-ink" : "text-slate hover:bg-paper"
              }`}
            >
              {view === v.key && (
                <motion.span layoutId="view" className="absolute inset-0 rounded-control border border-rule bg-paper" />
              )}
              <span className="relative">
                {v.label} <span className="money text-slate">{invoices.filter((i) => v.match(shownStatus(i))).length}</span>
              </span>
            </button>
          ))}
        </div>
      )}

      <div className="panel mt-3 overflow-hidden">
        <div className={`hidden border-b border-rule px-4 py-2 text-meta text-slate ${GRID}`} aria-hidden>
          <span />
          <span>Received</span>
          <span>Vendor</span>
          <span>Invoice</span>
          <span className="text-right">Amount</span>
          <span>PO</span>
          <span>Status</span>
          <span>Why</span>
          <span />
        </div>

        {rows.length === 0 ? (
          <div className="flex flex-col items-center gap-2 px-6 py-12 text-center">
            <Search size={20} strokeWidth={1.75} className="text-slate" aria-hidden />
            <p>
              {!loaded ? "Loading" : query ? `No invoice matches “${query}”.` : filter.active ? "No invoice matches the filters." : empty}
            </p>
          </div>
        ) : (
          <ul>
            <AnimatePresence initial={false}>
              {rows.map((invoice) => {
                const label = invoice.number ?? invoice.file;
                return (
                  <motion.li
                    layout="position"
                    key={invoice.id}
                    initial={{ opacity: 0, backgroundColor: "#eaf0fc" }}
                    animate={{ opacity: 1, backgroundColor: "#ffffff" }}
                    exit={{ opacity: 0 }}
                    className="border-b border-rule last:border-b-0"
                  >
                    <div
                      onClick={(e) => {
                        if ((e.target as HTMLElement).closest("a,button,input,label")) return;
                        navigate(invoice.status === "held" ? `/duplicates/${invoice.group}` : `/invoices/${invoice.id}`);
                      }}
                      className={`grid cursor-pointer grid-cols-[28px_minmax(0,1fr)_auto] gap-x-3 gap-y-1 px-4 py-3 transition-colors hover:bg-dock xl:py-2.5 ${GRID} ${
                        selected.has(invoice.id) ? "bg-interstate-tint hover:bg-interstate-tint" : ""
                      }`}
                    >
                      <label className="row-span-4 flex items-start pt-0.5 xl:row-span-1 xl:items-center xl:pt-0">
                        <input
                          type="checkbox"
                          checked={selected.has(invoice.id)}
                          onChange={() => toggle(invoice.id)}
                          aria-label={`Select ${label}`}
                          className="size-4 accent-interstate"
                        />
                      </label>
                      <span className="text-meta text-slate max-xl:order-4 max-xl:col-start-2">
                        <span className="money block max-xl:inline">{when(invoice.received)}</span>
                        <span className="block max-xl:inline max-xl:before:content-[',_']">
                          {invoice.channel === "email" ? "Emailed by" : "Uploaded by"} {invoice.uploadedBy}
                        </span>
                      </span>
                      <span className="min-w-0 max-xl:order-1">
                        <span className="line-clamp-2 font-medium">{invoice.vendor}</span>
                      </span>
                      <span className="line-clamp-2 break-words text-body max-xl:hidden">{invoice.number ?? <span className="text-slate">Missing</span>}</span>
                      <span className="money text-right font-medium max-xl:order-2">{money(invoice.amount)}</span>
                      <span className="text-body max-xl:hidden">
                        {invoice.po ? (
                          <PoLink po={invoice.po} from={invoice.id} />
                        ) : invoice.candidates.length ? (
                          invoice.candidates.map((po) => (
                            <span key={po} className="block">
                              <PoLink po={po} from={invoice.id} />
                            </span>
                          ))
                        ) : (
                          <span className="text-slate">—</span>
                        )}
                        {invoice.poMethod === "inferred" && <span className="block text-meta text-slate">not printed</span>}
                      </span>
                      <span className="max-xl:order-3 max-xl:col-start-2">
                        <StatusPill status={shownStatus(invoice)} />
                        {invoice.status === "processing" && <Progress invoice={invoice} />}
                      </span>
                      <span className="min-w-0 text-body leading-snug text-slate xl:line-clamp-2 max-xl:order-5 max-xl:col-span-2 max-xl:col-start-2" title={invoice.reason}>
                        <span className="xl:hidden">{label}: </span>
                        {invoice.reason}
                      </span>
                      <span className="flex justify-end max-xl:order-3 max-xl:col-start-3">
                        {invoice.status === "ready" ? (
                          <button id={`open-${invoice.id}`} className="btn btn-sm btn-primary" onClick={() => process([invoice])}>
                            Process
                          </button>
                        ) : (
                          <Link
                            id={`open-${invoice.id}`}
                            to={invoice.status === "held" ? `/duplicates/${invoice.group}` : `/invoices/${invoice.id}`}
                            className="btn btn-sm"
                          >
                            {invoice.status === "held" ? "Compare" : NEEDS_YOU.includes(invoice.status) ? "Review" : "Open"}
                            <span className="sr-only"> {label}</span>
                            <ChevronRight size={14} aria-hidden />
                          </Link>
                        )}
                      </span>
                    </div>
                  </motion.li>
                );
              })}
            </AnimatePresence>
          </ul>
        )}
      </div>

      <p className="mt-3 hidden text-meta text-slate lg:block">
        Keys: <kbd>J</kbd> and <kbd>K</kbd> move through invoices, <kbd>Enter</kbd> opens, <kbd>U</kbd> uploads, <kbd>/</kbd> searches. In an invoice, <kbd>A</kbd> approves and <kbd>R</kbd> rejects.
      </p>

      <AnimatePresence>
        {picked.length > 0 && (
          <motion.div
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 16 }}
            className="sticky bottom-3 mx-auto mt-3 flex w-fit flex-wrap items-center gap-3 rounded-panel bg-paper px-4 py-2.5 shadow-float"
          >
            <span className="text-body">
              <strong className="money font-semibold">{picked.length}</strong> selected,{" "}
              <span className="money">{money(sumMoney(picked.map((i) => i.amount)))}</span>
            </span>
            <button className="btn btn-sm btn-primary" disabled={!pickedReady.length} onClick={() => process(pickedReady)}>
              Process selected ({pickedReady.length})
            </button>
            <button className="btn btn-sm" onClick={() => setSelected(new Set())}>
              Clear
            </button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
