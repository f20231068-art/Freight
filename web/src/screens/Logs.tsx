import { Check, ChevronDown, CircleDashed, Flag, LoaderCircle, RotateCw } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { StatusPill } from "../components/StatusPill";
import { duration, money, when } from "../format";
import { Back } from "../nav";
import type { Status } from "../types";

interface Table {
  title: string | null;
  head: string[];
  rows: string[][];
}

interface Step {
  name: string;
  about: string;
  state: "done" | "flagged" | "running" | "waiting";
  found: string | null;
  ms: number | null;
  at: string | null;
  rules: { id: string; text: string }[];
  notes: string[];
  facts: [string, string][];
  tables: Table[];
}

interface Log {
  id: string;
  file: string;
  number: string | null;
  status: Status;
  paidAt: string | null;
  amount: string | null;
  headline: string;
  why: string;
  rules: { id: string; text: string }[];
  steps: Step[];
  events: { at: string; who: string; what: string; detail: string }[];
}

const MARK = {
  done: { Icon: Check, tone: "bg-ink text-white", word: "Passed" },
  flagged: { Icon: Flag, tone: "bg-need text-white", word: "Flagged" },
  running: { Icon: LoaderCircle, tone: "bg-interstate text-white", word: "Running" },
  waiting: { Icon: CircleDashed, tone: "border border-edge bg-paper text-slate", word: "Not run" },
};

/** Times arrive as UTC and are shown in the reader's own zone. */
const show = (value: string) => (/^\d{4}-\d\d-\d\dT/.test(value) ? when(value) : value);

function Detail({ step }: { step: Step }) {
  return (
    <div className="space-y-3 pb-3 text-[13px]">
      <p className="text-slate">{step.about}</p>
      {step.rules.length > 0 && (
        <div className="rounded-control bg-need-tint p-3">
          <p className="mb-1 font-semibold text-need">Rules raised here</p>
          <ul className="space-y-1">
            {step.rules.map((rule) => (
              <li key={rule.id + rule.text} className="flex flex-wrap items-baseline justify-between gap-x-3">
                <span>{rule.text}</span>
                <span className="text-[11px] text-slate">{rule.id}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {step.notes.length > 0 && <p>Noted: {step.notes.join("; ")}</p>}
      {step.facts.length > 0 && (
        <dl className="money">
          {step.facts.map(([label, value]) => (
            <div key={label} className="grid grid-cols-[minmax(110px,190px)_minmax(0,1fr)] gap-3 border-b border-rule py-1.5 last:border-b-0">
              <dt className="text-slate">{label}</dt>
              <dd className="break-all">{show(value)}</dd>
            </div>
          ))}
        </dl>
      )}
      {step.tables.map((table) => (
        <div key={table.head.join()} className="overflow-x-auto">
          {table.title && <p className="mb-1 font-semibold">{table.title}</p>}
          <table className="money w-full text-left">
            <thead>
              <tr className="border-b border-edge text-[12px] text-slate">
                {table.head.map((h) => (
                  <th key={h} className="py-1 pr-3 font-medium">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {table.rows.map((row, i) => (
                <tr key={i} className="border-b border-rule align-top">
                  {row.map((cell, j) => (
                    <td key={j} className="py-1.5 pr-3">
                      {show(cell)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </div>
  );
}

/** What happened to one invoice: each step opens to show what it did. */
export function Logs() {
  const { id } = useParams();
  const [log, setLog] = useState<Log | null>(null);
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState<Set<number>>(new Set());

  const load = useCallback(async () => {
    try {
      const response = await fetch(`/api/invoices/${id}/logs`);
      if (!response.ok) throw new Error();
      const next: Log = await response.json();
      setLog(next);
      setFailed(false);
      return next;
    } catch {
      setFailed(true);
      return null;
    }
  }, [id]);

  useEffect(() => {
    // Open the first step, and any step that flagged something.
    void load().then((next) => next && setOpen(new Set([0, ...next.steps.flatMap((s, i) => (s.state === "flagged" ? [i] : []))])));
  }, [load]);

  if (!log)
    return (
      <p className="p-5" role="status">
        {failed ? "The log could not be loaded." : "Loading the log"}
      </p>
    );

  const all = open.size === log.steps.length;
  const toggle = (index: number) =>
    setOpen((old) => {
      const next = new Set(old);
      if (!next.delete(index)) next.add(index);
      return next;
    });

  return (
    <div className="mx-auto max-w-4xl px-3 py-4 sm:px-5">
      <div className="flex flex-wrap items-center gap-3">
        <Back to={`/invoices/${log.id}`} label="Invoice" />
        <h1 className="min-w-0 truncate text-[20px] font-bold">Log: {log.number ?? log.file}</h1>
        <span className="money">{money(log.amount)}</span>
        <StatusPill status={log.status === "approved" && log.paidAt ? "paid" : log.status} />
        <button className="btn btn-sm ml-auto" onClick={() => void load()}>
          <RotateCw size={13} aria-hidden /> Refresh
        </button>
      </div>

      <section className="panel mt-3 p-4">
        <h2 className="text-[16px] font-bold">{log.headline}</h2>
        {log.why && <p className="mt-0.5 text-[13px]">{log.why}</p>}
      </section>

      <div className="mt-4 flex items-center justify-between">
        <h2 className="text-[16px] font-bold">Step by step</h2>
        <button className="btn btn-sm" onClick={() => setOpen(all ? new Set() : new Set(log.steps.map((_, i) => i)))}>
          {all ? "Close all" : "Open all"}
        </button>
      </div>
      <ol className="panel mt-2 divide-y divide-rule">
        {log.steps.map((step, index) => {
          const { Icon, tone, word } = MARK[step.state];
          const expanded = open.has(index);
          return (
            <li key={step.name}>
              <button
                className="flex w-full items-center gap-3 px-4 py-2.5 text-left transition-colors hover:bg-dock"
                aria-expanded={expanded}
                onClick={() => toggle(index)}
              >
                <span className={`grid size-5 shrink-0 place-items-center rounded-full ${tone}`}>
                  <Icon size={12} strokeWidth={2.5} aria-hidden />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block font-medium">
                    {index + 1}. {step.name} <span className="sr-only">{word}</span>
                  </span>
                  <span className={`block text-[12px] ${step.state === "flagged" ? "text-need" : "text-slate"}`}>{step.found ?? word}</span>
                </span>
                <span className="money shrink-0 text-[12px] text-slate">{step.ms ? duration(step.ms) : ""}</span>
                <ChevronDown size={15} className={`shrink-0 text-slate transition-transform ${expanded ? "rotate-180" : ""}`} aria-hidden />
              </button>
              <AnimatePresence initial={false}>
                {expanded && (
                  <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
                    <div className="px-4 pl-12">
                      <Detail step={step} />
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>
            </li>
          );
        })}
      </ol>

      <h2 className="mt-4 text-[16px] font-bold">Timeline</h2>
      <ul className="panel mt-2 divide-y divide-rule">
        {log.events.map((event, i) => (
          <li key={i} className="grid gap-x-4 px-4 py-2 text-[13px] sm:grid-cols-[110px_minmax(0,1fr)]">
            <span className="money text-slate">{when(event.at)}</span>
            <span>
              <span className="font-medium">{event.what}</span> by {event.who}
              {event.detail && <span className="block text-[12px] text-slate">{event.detail}</span>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
