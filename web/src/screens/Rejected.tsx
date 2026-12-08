import { ClipboardCopy } from "lucide-react";
import { motion } from "motion/react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ReasonButton } from "../components/ReasonButton";
import { StatusPill } from "../components/StatusPill";
import { useFilters } from "../filters";
import { money, sumMoney, when } from "../format";
import { useRememberList, useView } from "../nav";
import { useStore } from "../store";
import { matches } from "./Inbox";

const VIEWS = [
  { key: "rejected", label: "Rejected", means: "Turned down. The vendor has to send a corrected invoice." },
  { key: "duplicate", label: "Duplicates", means: "A repeat you threw out because you kept the earlier copy." },
  { key: "superseded", label: "Superseded", means: "An earlier version you replaced by keeping the newer one." },
] as const;

/** Everything that will not be paid, why, and what to tell the vendor. */
export function Rejected() {
  const { invoices: everything, send, notify } = useStore();
  const filter = useFilters();
  const invoices = everything.filter(filter.invoice);
  const [view, setView] = useView("rejected");
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const query = params.get("q") ?? "";
  const rows = invoices.filter((i) => i.status === view && matches(i, query));
  useRememberList(rows.map((i) => i.id));

  return (
    <div className="px-3 py-4 sm:px-5 sm:py-5">
      <h1 className="text-[28px] font-bold leading-tight">Rejected</h1>
      <p className="mt-0.5 text-slate">Everything that will not be paid, and why.</p>

      <div className="mt-4 flex gap-1" role="group" aria-label="Filter">
        {VIEWS.map((v) => (
          <button
            key={v.key}
            aria-pressed={view === v.key}
            onClick={() => setView(v.key)}
            className={`relative h-8 whitespace-nowrap rounded-control px-3 text-[13px] pointer-coarse:h-11 ${view === v.key ? "font-semibold" : "text-slate hover:bg-paper"}`}
          >
            {view === v.key && <motion.span layoutId="rejected-view" className="absolute inset-0 rounded-control border border-rule bg-paper" />}
            <span className="relative">
              {v.label} <span className="money text-slate">{invoices.filter((i) => i.status === v.key).length}</span>
            </span>
          </button>
        ))}
      </div>

      <p className="mt-2 text-[13px]">{VIEWS.find((v) => v.key === view)!.means}</p>

      {rows.length > 0 && (
        <p className="money mt-2 text-[13px] text-slate">
          {money(sumMoney(rows.map((i) => i.amount)))} not paid across {rows.length} {rows.length === 1 ? "invoice" : "invoices"}.
        </p>
      )}

      <div className="panel mt-3 overflow-hidden">
        {rows.length === 0 ? (
          <p className="px-4 py-10 text-center">{query ? `Nothing matches “${query}”.` : "Nothing here."}</p>
        ) : (
          <ul className="divide-y divide-rule">
            {rows.map((i) => (
              <li
                key={i.id}
                onClick={(e) => !(e.target as HTMLElement).closest("a,button,blockquote,dialog,label") && navigate(`/invoices/${i.id}`)}
                className="flex cursor-pointer flex-wrap items-start gap-x-5 gap-y-2 px-4 py-3 transition-colors hover:bg-dock"
              >
                <div className="w-52 min-w-0">
                  <p className="truncate font-medium">{i.vendor === i.file ? "Vendor not read" : i.vendor}</p>
                  <p className="truncate text-[13px]">
                    <Link to={`/invoices/${i.id}`} className="text-interstate underline-offset-2 hover:underline">
                      {i.number ?? i.file}
                    </Link>
                  </p>
                  <p className="money text-[12px] text-slate">{when(i.received)}</p>
                </div>
                <p className="money w-24 text-right font-medium">{money(i.amount)}</p>
                <div className="min-w-60 flex-1 text-[13px]">
                  <p className="font-medium">{i.headline}</p>
                  <p className="text-slate">{i.why}</p>
                  {i.vendorNote && <blockquote className="mt-1.5 rounded-control bg-dock p-2.5 text-[12px]">{i.vendorNote}</blockquote>}
                </div>
                <div className="flex flex-col items-end gap-2">
                  <StatusPill status={i.status} />
                  {i.vendorNote && (
                    <button
                      className="btn btn-sm"
                      onClick={() =>
                        navigator.clipboard.writeText(i.vendorNote!).then(
                          () => notify("Note copied"),
                          () => notify("Could not copy.", true),
                        )
                      }
                    >
                      <ClipboardCopy size={14} aria-hidden /> Copy note
                    </button>
                  )}
                  {i.status === "rejected" && (
                    <ReasonButton label="Reopen" reasons={["Rejected in error", "Vendor explained it"]} onChoose={(reason) => send(`/api/invoices/${i.id}/reopen`, { reason }, "Reopened")} />
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
