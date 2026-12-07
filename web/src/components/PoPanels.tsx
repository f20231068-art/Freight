import { Check, ChevronDown, Minus, X } from "lucide-react";
import { motion } from "motion/react";
import { useState } from "react";
import { isNegative, money, percent } from "../format";
import { PoLink } from "./PoLink";
import type { Allocation, Balance, Criterion } from "../types";

const CRITERIA: Record<string, string> = {
  items: "Items",
  reference: "Shipment reference",
  rates: "Rates",
  dates: "Dates",
  balance: "Balance",
};

function Mark({ c }: { c: Criterion }) {
  const earned = Number(c.earned);
  if (earned >= c.possible) return <Check size={14} className="text-ok" aria-label="Met" />;
  if (earned <= 0) return <X size={14} className="text-stop" aria-label="Not met" />;
  return <Minus size={14} className="text-need" aria-label="Partly met" />;
}

/** Why the invoice was, or was not, put on each PO. Scores come from the rule engine. */
export function WhyThisPo({
  allocation,
  chosen,
  byPerson,
  from,
}: {
  from: string;
  allocation: Allocation[];
  chosen: string | null;
  byPerson: boolean;
}) {
  const [open, setOpen] = useState<string | null>(chosen ?? allocation[0]?.po ?? null);
  return (
    <section aria-labelledby="why-po" className="panel p-4">
      <h2 id="why-po" className="text-[14px] font-bold">
        {chosen && !byPerson ? `Why ${chosen}` : "How the POs compare"}
      </h2>
      <p className="mt-0.5 text-[12px] text-slate">No PO number is printed, so each open PO from this vendor was scored.</p>
      <ul className="mt-2 divide-y divide-rule">
        {allocation.map((a) => (
          <li key={a.po} className="py-2">
            <button className="w-full text-left" aria-expanded={open === a.po} onClick={() => setOpen(open === a.po ? null : a.po)}>
              <span className="flex items-center justify-between gap-2 text-[13px]">
                <span className={chosen === a.po ? "font-semibold" : ""}>
                  {a.po}
                  {chosen === a.po && <span className="ml-2 text-[12px] font-medium text-interstate">Chosen</span>}
                </span>
                <span className="money flex items-center gap-1 text-slate">
                  {a.score} out of 100
                  <ChevronDown
                    size={14}
                    className={`transition-transform duration-200 ${open === a.po ? "rotate-180" : ""}`}
                    aria-hidden
                  />
                </span>
              </span>
              <span className="mt-1 block h-1.5 overflow-hidden rounded-full bg-dock">
                <motion.span
                  className={`block h-full rounded-full ${a.blocker ? "bg-edge" : "bg-interstate"}`}
                  initial={{ width: 0 }}
                  animate={{ width: `${a.score}%` }}
                  transition={{ duration: 0.5, ease: "easeOut" }}
                />
              </span>
              {a.blocker && <span className="mt-1 block text-[12px] text-slate">Set aside: {a.blocker}</span>}
            </button>
            {open === a.po && (
              <ul className="mt-2 space-y-1.5">
                {a.criteria.map((c) => (
                  <li key={c.key} className="grid grid-cols-[16px_minmax(0,1fr)_auto] items-start gap-x-2 text-[12px]">
                    <span className="pt-0.5">
                      <Mark c={c} />
                    </span>
                    <span>
                      <span className="font-medium">{CRITERIA[c.key] ?? c.key}</span>
                      <span className="block text-slate">{c.detail}</span>
                    </span>
                    <span className="money text-slate">
                      {c.earned} / {c.possible}
                    </span>
                  </li>
                ))}
                <li className="pl-6 text-[12px]">
                  <PoLink po={a.po} from={from} label={`Open ${a.po}`} />
                </li>
              </ul>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function PoBalance({ balance, from }: { balance: Balance; from: string }) {
  const over = isNegative(balance.after);
  const billed = percent(balance.billed, balance.approved);
  const invoice = Math.min(100 - billed, percent(balance.invoice, balance.approved));
  const rows: [string, string][] = [
    ["Approved", balance.approved],
    ["Already billed", balance.billed],
    ["Reserved by others", balance.reserved],
    ["Available", balance.available],
    ["This invoice", balance.invoice],
  ];
  return (
    <section aria-labelledby="balance" className="panel p-4">
      <h2 id="balance" className="text-[14px] font-bold">
        <PoLink po={balance.po} from={from} /> balance
      </h2>
      <div className="mt-2.5 flex h-2 gap-px overflow-hidden rounded-full bg-dock" aria-hidden>
        <motion.span className="bg-ink" initial={{ width: 0 }} animate={{ width: `${billed}%` }} />
        <motion.span className={over ? "bg-need" : "bg-interstate"} initial={{ width: 0 }} animate={{ width: `${invoice}%` }} />
      </div>
      <dl className="money mt-3 space-y-1 text-[13px]">
        {rows.map(([name, value]) => (
          <div key={name} className="flex justify-between gap-3">
            <dt className="text-slate">{name}</dt>
            <dd>{money(value)}</dd>
          </div>
        ))}
        <div className={`flex justify-between gap-3 border-t border-rule pt-1.5 font-semibold ${over ? "text-need" : ""}`}>
          <dt>{over ? "Short by" : "Left after this"}</dt>
          <dd>{money(balance.after.replace("-", ""))}</dd>
        </div>
      </dl>
    </section>
  );
}
