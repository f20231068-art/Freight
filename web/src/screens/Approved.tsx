import { Banknote, CircleCheck, Clock, Download, PauseCircle } from "lucide-react";
import { motion } from "motion/react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { PayButton } from "../components/PayButton";
import { PoLink } from "../components/PoLink";
import { useFilters } from "../filters";
import { money, sumMoney, when } from "../format";
import { useRememberList, useView } from "../nav";
import { useStore } from "../store";
import type { Invoice } from "../types";
import { matches } from "./Inbox";

const VIEWS = [
  { key: "all", label: "All", match: () => true },
  { key: "due", label: "Ready to pay", match: (i: Invoice) => !i.paidAt },
  { key: "paid", label: "Paid", match: (i: Invoice) => Boolean(i.paidAt) },
];

const GRID = "lg:grid lg:grid-cols-[112px_minmax(130px,1.4fr)_minmax(90px,1fr)_88px_100px_96px_220px] lg:items-center lg:gap-x-3";

const approver = (i: Invoice) => i.approvedBy ?? "";
/** Less than the invoice total when only a difference was approved. */
const payable = (i: Invoice) => i.approvedAmount ?? i.amount;

/** Vendor text is untrusted: stop a spreadsheet from running it as a formula. */
const cell = (value: string) => `"${(/^[=+\-@\t\r]/.test(value) ? `'${value}` : value).replaceAll('"', '""')}"`;

function download(rows: Invoice[]) {
  const header = ["Vendor", "Invoice", "PO", "Amount", "Approved at (UTC)", "Approved by", "Paid at (UTC)"];
  const body = rows.map((i) =>
    [i.vendor, i.number ?? "", i.po ?? "", payable(i) ?? "", i.approvedAt ?? "", approver(i), i.paidAt ?? ""]
      .map(cell)
      .join(","),
  );
  const url = URL.createObjectURL(new Blob([[header.map(cell).join(","), ...body].join("\r\n")], { type: "text/csv" }));
  const link = Object.assign(document.createElement("a"), { href: url, download: "approved-invoices.csv" });
  link.click();
  URL.revokeObjectURL(url);
}

export function Approved() {
  const { invoices, groups } = useStore();
  const filter = useFilters();
  const [view, setView] = useView("all");
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const query = params.get("q") ?? "";

  const approved = invoices
    .filter((i) => i.status === "approved" && filter.invoice(i))
    .sort((a, b) => (b.approvedAt ?? "").localeCompare(a.approvedAt ?? ""));
  const rows = approved.filter(VIEWS.find((v) => v.key === view)!.match).filter((i) => matches(i, query));
  useRememberList(rows.map((i) => i.id));
  const due = approved.filter((i) => !i.paidAt);
  const onHold = groups.filter(
    (g) => !g.decision && g.members.some((m) => invoices.find((i) => i.id === m.id && i.status === "held" && i.approvedAt)),
  );

  const summary = [
    { label: "Ready to pay", list: due, Icon: Clock },
    { label: "Paid", list: approved.filter((i) => i.paidAt), Icon: Banknote },
    { label: "All approved", list: approved, Icon: CircleCheck },
  ];

  const heldVendors = new Set(onHold.map((g) => g.vendor)).size;

  return (
    <div className="px-3 py-4 sm:px-5 sm:py-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-page font-bold leading-tight">Approved</h1>
        </div>
        <button className="btn" disabled={!rows.length} onClick={() => download(rows)}>
          <Download size={15} aria-hidden /> Export CSV ({rows.length})
        </button>
      </div>

      <dl className="panel mt-4 grid divide-rule max-sm:divide-y sm:grid-cols-3 sm:divide-x">
        {summary.map(({ label, list, Icon }) => (
          <div key={label} className="px-4 py-3">
            <dt className="flex items-center gap-1.5 text-body text-slate">
              <Icon size={15} strokeWidth={1.75} className={label === "Paid" ? "text-interstate" : ""} aria-hidden /> {label}
            </dt>
            <dd className="money mt-0.5 font-display text-title font-bold">
              {money(sumMoney(list.map(payable)))}
              <span className="ml-2 font-sans text-body font-normal text-slate">
                {list.length} {list.length === 1 ? "invoice" : "invoices"}
              </span>
            </dd>
          </div>
        ))}
      </dl>

      {/* One line however many there are: warnings never stack. */}
      {onHold.length > 0 && (
        <p className="mt-3 flex flex-wrap items-center gap-2 rounded-panel bg-need-tint px-4 py-2.5 text-body text-need">
          <PauseCircle size={16} aria-hidden />
          <span>
            {onHold.length === 1
              ? `One approved invoice from ${onHold[0].vendor} is on hold while a possible duplicate is checked.`
              : `${onHold.length} approved invoices from ${heldVendors === 1 ? onHold[0].vendor : `${heldVendors} vendors`} are on hold while possible duplicates are checked.`}
          </span>
          <Link to={onHold.length === 1 ? `/duplicates/${onHold[0].id}` : "/duplicates"} className="font-semibold underline underline-offset-2">
            {onHold.length === 1 ? "Compare them" : "Review duplicates"}
          </Link>
        </p>
      )}

      <div className="mt-4 flex gap-1" role="group" aria-label="Filter">
        {VIEWS.map((v) => (
          <button
            key={v.key}
            aria-pressed={view === v.key}
            onClick={() => setView(v.key)}
            className={`relative h-8 whitespace-nowrap rounded-control px-3 text-body pointer-coarse:h-11 ${
              view === v.key ? "font-semibold" : "text-slate hover:bg-paper"
            }`}
          >
            {view === v.key && (
              <motion.span layoutId="approved-view" className="absolute inset-0 rounded-control border border-rule bg-paper" />
            )}
            <span className="relative">
              {v.label} <span className="money text-slate">{approved.filter(v.match).length}</span>
            </span>
          </button>
        ))}
      </div>

      <div className="panel mt-3 overflow-hidden">
        <div className={`hidden border-b border-rule px-4 py-2 text-meta text-slate ${GRID}`} aria-hidden>
          <span>Approved</span>
          <span>Vendor</span>
          <span>Invoice</span>
          <span>PO</span>
          <span className="text-right">Amount</span>
          <span>Approved by</span>
          <span>Payment</span>
        </div>
        {rows.length === 0 ? (
          <p className="px-4 py-10 text-center">
            {query ? `No approved invoice matches “${query}”.` : filter.active ? "Nothing matches the filters." : "Nothing here yet."}
          </p>
        ) : (
          <ul>
            {rows.map((i) => (
              <li key={i.id} className="border-b border-rule last:border-b-0">
                <div
                  onClick={(e) => !(e.target as HTMLElement).closest("a,button") && navigate(`/invoices/${i.id}`)}
                  className={`grid cursor-pointer grid-cols-[minmax(0,1fr)_auto] gap-x-3 gap-y-0.5 px-4 py-3 text-body transition-colors hover:bg-dock ${GRID}`}
                >
                  <span className="money text-slate max-lg:order-3">{i.approvedAt ? when(i.approvedAt) : ""}</span>
                  <span className="min-w-0 truncate text-body font-medium max-lg:order-1">{i.vendor}</span>
                  <Link to={`/invoices/${i.id}`} className="truncate underline-offset-2 hover:underline max-lg:order-5">
                    {i.number}
                  </Link>
                  <span className="max-lg:hidden">{i.po ? <PoLink po={i.po} from={i.id} /> : "—"}</span>
                  <span className="money text-right text-body font-medium max-lg:order-2">{money(payable(i))}</span>
                  <span className="max-lg:order-4 max-lg:text-right">{approver(i)}</span>
                  <span className="flex flex-wrap items-center gap-2 max-lg:order-6 max-lg:justify-end">
                    {!i.paidAt && <PayButton invoice={i} small />}
                    <span
                      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-meta font-medium ${
                        i.paidAt ? "bg-interstate-tint text-interstate" : "bg-ok-tint text-ok"
                      }`}
                    >
                      {i.paidAt ? <Banknote size={13} aria-hidden /> : <Clock size={13} aria-hidden />}
                      {i.paidAt ? `Paid ${when(i.paidAt).split(",")[0]}` : "Ready to pay"}
                    </span>
                  </span>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
