import { Check, Download, History, Pencil, Plus, TriangleAlert } from "lucide-react";
import { motion } from "motion/react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { StatusPill } from "../components/StatusPill";
import { useFilters } from "../filters";
import { day, isNegative, money, percent, subtractMoney, when } from "../format";
import { Back, useRememberList } from "../nav";
import { useStore } from "../store";
import type { Invoice, PurchaseOrder } from "../types";

/** Paid, approved but unpaid, reserved, and what is left, as one bar. */
function Usage({ order }: { order: PurchaseOrder }) {
  const parts = [
    { value: order.paid, tone: "bg-interstate", label: "Cleared" },
    { value: order.unpaid, tone: "bg-ok", label: "Approved, not cleared" },
    { value: order.reserved, tone: "bg-need", label: "Reserved" },
  ];
  return (
    <span className="flex h-2 w-full gap-px overflow-hidden rounded-full bg-dock" aria-hidden>
      {parts.map((p) => (
        <motion.span
          key={p.label}
          className={p.tone}
          title={`${p.label} ${money(p.value)}`}
          initial={{ width: 0 }}
          animate={{ width: `${percent(p.value, order.approved)}%` }}
        />
      ))}
    </span>
  );
}

const STATE = {
  open: "Open",
  partially_billed: "Partly billed",
  fully_billed: "Fully billed",
  closed: "Closed",
  cancelled: "Cancelled",
  expired: "Expired",
};

function expiry(order: PurchaseOrder): { words: string; tone: string } {
  if (order.daysLeft === null) return { words: "No expiry", tone: "text-slate" };
  if (order.daysLeft < 0) return { words: "Expired", tone: "text-stop" };
  if (order.daysLeft <= 30)
    return { words: order.daysLeft === 0 ? "Expires today" : `${order.daysLeft} days left`, tone: "text-need" };
  return { words: `${order.daysLeft} days left`, tone: "text-slate" };
}

export function PurchaseOrders() {
  const { pos, loaded } = useStore();
  const filter = useFilters();
  const [params] = useSearchParams();
  const query = (params.get("q") ?? "").toLowerCase();
  const rows = pos.filter((p) => filter.order(p) && `${p.po} ${p.vendor}`.toLowerCase().includes(query));
  const grid =
    "xl:grid xl:grid-cols-[80px_minmax(120px,1.3fr)_100px_100px_100px_90px_110px_112px] xl:items-center xl:gap-x-3";

  return (
    <div className="px-3 py-4 sm:px-5 sm:py-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[28px] font-bold leading-tight">Purchase orders</h1>
          <p className="mt-0.5 text-slate">What was agreed, what has cleared, what is waiting and what is left.</p>
        </div>
        <Link to="/purchase-orders/new" className="btn btn-primary">
          <Plus size={15} aria-hidden /> New PO
        </Link>
      </div>
      <div className="panel mt-4 overflow-hidden">
        <div className={`hidden border-b border-rule px-4 py-2 text-[12px] text-slate ${grid}`} aria-hidden>
          <span>PO</span>
          <span>Vendor</span>
          <span className="text-right">Approved</span>
          <span className="text-right">Cleared</span>
          <span className="text-right">Not cleared</span>
          <span className="text-right">Reserved</span>
          <span className="text-right">Left</span>
          <span>Expires</span>
        </div>
        {rows.length === 0 && (
          <p className="px-4 py-10 text-center">
            {!loaded ? "Loading" : query || filter.active ? "No purchase order matches your search and filters." : "No purchase orders yet."}
          </p>
        )}
        <ul>
          {rows.map((order) => {
            const ends = expiry(order);
            const cells: [string, string, string?][] = [
              ["Approved", order.approved],
              ["Cleared", order.paid],
              ["Not cleared", order.unpaid],
              ["Reserved", order.reserved],
              ["Left", order.available, "font-semibold"],
            ];
            return (
              <li key={order.po} className="border-b border-rule last:border-b-0">
                <Link
                  to={`/purchase-orders/${order.po}`}
                  className={`grid grid-cols-2 gap-x-3 gap-y-1 px-4 py-3 text-[13px] transition-colors hover:bg-dock ${grid}`}
                >
                  <span className="font-semibold text-interstate">{order.po}</span>
                  <span className="truncate max-xl:text-right">{order.vendor}</span>
                  {cells.map(([name, value, extra]) => (
                    <span key={name} className={`money xl:text-right ${extra ?? ""}`}>
                      <span className="text-slate xl:hidden">{name} </span>
                      {money(value)}
                    </span>
                  ))}
                  <span>
                    <span className="money block">{day(order.validTill)}</span>
                    <span className={`text-[12px] ${ends.tone}`}>
                      {order.status === "closed" || order.status === "cancelled" ? STATE[order.status] : ends.words}
                    </span>
                  </span>
                  <span className="col-span-full pt-1">
                    <Usage order={order} />
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}

/** The invoice's charges beside what the PO agreed for each. */
function Against({ order, invoice }: { order: PurchaseOrder; invoice: Invoice }) {
  const mine = invoice.po === order.po;
  return (
    <section aria-labelledby="against" className="panel p-4">
      <h2 id="against" className="text-[16px] font-bold">
        Compared with {invoice.number ?? invoice.file}
      </h2>
      <p className="money text-[13px] text-slate">
        {invoice.vendor}, {money(invoice.amount)}
      </p>
      {!mine ? (
        <p className="mt-2 text-[13px]">This invoice has not been matched to {order.po} line by line.</p>
      ) : (
        <table className="money mt-3 w-full text-[13px]">
          <thead>
            <tr className="border-b border-edge text-left text-[12px] text-slate">
              <th className="py-1.5 font-medium">Billed</th>
              <th className="py-1.5 pl-3 text-right font-medium">Amount</th>
              <th className="py-1.5 pl-3 font-medium">On this PO</th>
            </tr>
          </thead>
          <tbody>
            {invoice.lines.map((line, i) => {
              const agreed = order.lines.find((l) => l.no === line.poLine);
              const good = line.onPo === "matched" || line.onPo === "type_allowed";
              return (
                <tr key={i} className="border-b border-rule align-top">
                  <td className="py-2">{line.description}</td>
                  <td className="py-2 pl-3 text-right">{money(line.amount)}</td>
                  <td className="py-2 pl-3">
                    <span className={`flex gap-1.5 ${good ? "text-ok" : "text-need"}`}>
                      {good ? (
                        <Check size={14} className="mt-0.5 shrink-0" aria-hidden />
                      ) : (
                        <TriangleAlert size={14} className="mt-0.5 shrink-0" aria-hidden />
                      )}
                      <span>
                        {agreed
                          ? `Line ${agreed.no}${agreed.rate ? `, agreed ${money(agreed.rate)}` : ""}`
                          : line.onPo === "type_allowed"
                            ? "Allowed extra"
                            : line.onPo
                              ? "Not on this PO"
                              : "Not checked"}
                      </span>
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </section>
  );
}

function rules(o: PurchaseOrder): [string, string][] {
  const list: [string, string][] = [
    ["Vendor", `Only ${o.vendor} may bill this PO.`],
    ["Dates", `Service dates between ${day(o.validFrom)} and ${day(o.validTill)}.`],
    [
      "Rates",
      o.rateCeilingOnly
        ? `At most ${o.rateThreshold}% above the agreed rate; below is fine.`
        : `Within ${o.rateThreshold}% of the agreed rate, either way.`,
    ],
    [
      "Over-run",
      `Up to the lower of ${o.tolerancePct ?? "2"}% and ${money(o.toleranceCap ?? "500")} over what is left passes (today: ${money(o.tolerance)}).`,
    ],
    [
      "Extras",
      `${o.extras.length ? `Allowed: ${o.extras.join(", ").replaceAll("_", " ")}. ` : "None listed. "}Others need review above the lower of $250 or 5% of the invoice.`,
    ],
    ["Tax", `Compared ${o.basis === "gross" ? "including" : "before"} tax.`],
  ];
  if (o.requiresItemisation) list.push(["Detail", "Invoices must be itemised."]);
  if (o.singleShipment) list.push(["Shipment", "Raised for one shipment; a much lower bill is noted."]);
  return list;
}

const COUNTED = { paid: "Cleared", unpaid: "Not cleared yet", held: "Under review", unreserved: "Under review, nothing reserved" };
const ACTIONS: Record<string, string> = { create_po: "Created", change_po: "Changed" };

export function PurchaseOrderPage() {
  const { po } = useParams();
  const [params] = useSearchParams();
  const { invoices, pos, loaded } = useStore();
  const order = pos.find((p) => p.po === po);
  useRememberList(order?.invoices.map((i) => i.id) ?? []);

  if (!order)
    return (
      <div className="p-5">
        <h1 className="text-[20px] font-bold">{loaded ? `No purchase order ${po}` : "Loading"}</h1>
        <Link to="/purchase-orders" className="btn mt-3">
          All purchase orders
        </Link>
      </div>
    );

  const from = invoices.find((i) => i.id === params.get("invoice"));
  const ends = expiry(order);
  const tiles: { label: string; value: string; note: string; dot?: string; tone?: string }[] = [
    { label: "Approved", value: money(order.approved), note: `PO value, ${order.basis === "gross" ? "with" : "before"} tax` },
    { label: "Cleared", value: money(order.paid), note: "Approved and paid", dot: "bg-interstate" },
    { label: "Approved, not cleared", value: money(order.unpaid), note: "Waiting for payment", dot: "bg-ok" },
    { label: "Reserved", value: money(order.reserved), note: "Still under review", dot: "bg-need" },
    { label: "Left", value: money(order.available), note: "Can still be billed", dot: "bg-edge" },
    { label: "Expires", value: day(order.validTill), note: ends.words, tone: ends.tone },
  ];
  const meta: [string, string | undefined][] = [
    ["Vendor", order.vendor],
    ["Vendor contact", order.terms.vendor_contact],
    ["Bill to", "Meridian Foods, Accounts Payable"],
    ["Revision", String(order.revision)],
    ["Issued", order.terms.issued_on ? day(order.terms.issued_on) : undefined],
    ["Valid from", day(order.validFrom)],
    ["Expires", day(order.validTill)],
    ["Buyer contact", [order.terms.buyer_name, order.terms.buyer_email].filter(Boolean).join(", ")],
    ["Payment terms", order.terms.payment_terms],
    ["Freight terms", order.terms.freight_terms],
    ["Ship via", order.terms.ship_via],
    ["Ship from", order.terms.ship_from],
    ["Ship to", order.terms.ship_to],
    ["Shipment refs", order.refs.join(", ")],
  ];
  const showLimit = order.lines.some((l) => l.maxQty || l.maxAmount);

  return (
    <div className="px-3 py-4 sm:px-5">
      <div className="flex flex-wrap items-center gap-3">
        <Back to={from ? `/invoices/${from.id}` : "/purchase-orders"} label={from ? "Invoice" : "Purchase orders"} />
        <h1 className="text-[20px] font-bold">{order.po}</h1>
        <span className={`text-[13px] ${order.ended ? "text-stop" : "text-slate"}`}>
          {order.ended ? "Past its expiry date" : STATE[order.status]}
        </span>
        <span className="ml-auto flex gap-2">
          <Link to={`/purchase-orders/${order.po}/edit`} className="btn btn-sm">
            <Pencil size={14} aria-hidden /> Edit
          </Link>
          <a href={`/api/pos/${order.po}/pdf`} download={`${order.po}.pdf`} className="btn btn-sm btn-primary">
            <Download size={14} aria-hidden /> Download PDF
          </a>
        </span>
      </div>

      <dl className="panel mt-3 grid grid-cols-2 gap-px overflow-hidden bg-rule sm:grid-cols-3 xl:grid-cols-6">
        {tiles.map((t) => (
          <div key={t.label} className="bg-paper px-4 py-3">
            <dt className="flex items-center gap-1.5 text-[12px] text-slate">
              {t.dot && <span className={`size-2 rounded-full ${t.dot}`} aria-hidden />}
              {t.label}
            </dt>
            <dd className="money font-display text-[20px] font-bold">{t.value}</dd>
            <dd className={`text-[12px] ${t.tone ?? "text-slate"}`}>{t.note}</dd>
          </div>
        ))}
      </dl>
      <div className="mt-2">
        <Usage order={order} />
      </div>
      {isNegative(order.available) && (
        <p className="mt-2 rounded-control bg-need-tint px-3 py-2 text-[13px] text-need">
          This PO is over-committed by {money(subtractMoney("0", order.available))}.
        </p>
      )}

      <div className="mt-3 grid items-start gap-3 xl:grid-cols-[minmax(0,1fr)_420px]">
        <div className="min-w-0 space-y-3">
          <section className="panel p-4 sm:p-5" aria-label="Purchase order details">
            <dl className="grid gap-x-8 gap-y-1.5 text-[13px] sm:grid-cols-2">
              {meta.map(([name, value]) => (
                <div key={name} className="grid grid-cols-[108px_minmax(0,1fr)] gap-2">
                  <dt className="text-slate">{name}</dt>
                  <dd className="break-words">{value || "—"}</dd>
                </div>
              ))}
            </dl>
            {order.terms.description && <p className="mt-3 text-[13px]">{order.terms.description}</p>}
            <div className="mt-4 overflow-x-auto">
              <table className="money w-full text-[13px]">
                <thead>
                  <tr className="border-b border-edge text-left text-[12px] text-slate">
                    <th className="py-1.5 pr-3 font-medium">Line</th>
                    <th className="py-1.5 font-medium">Agreed service</th>
                    <th className="py-1.5 pl-3 text-right font-medium">Unit</th>
                    <th className="py-1.5 pl-3 text-right font-medium">Rate</th>
                    {showLimit && <th className="py-1.5 pl-3 text-right font-medium">Limit</th>}
                  </tr>
                </thead>
                <tbody>
                  {order.lines.map((line) => (
                    <tr key={line.no} className="border-b border-rule">
                      <td className="py-2 pr-3">{line.no}</td>
                      <td className="py-2">{line.description}</td>
                      <td className="py-2 pl-3 text-right">{line.unit ?? ""}</td>
                      <td className="py-2 pl-3 text-right">{line.rate ? money(line.rate) : "Not fixed"}</td>
                      {showLimit && (
                        <td className="py-2 pl-3 text-right">
                          {[line.maxQty && `${line.maxQty} ${line.unit ?? ""}`, line.maxAmount && money(line.maxAmount)]
                            .filter(Boolean)
                            .join(", ")}
                        </td>
                      )}
                    </tr>
                  ))}
                  {order.lines.length === 0 && (
                    <tr>
                      <td colSpan={5} className="py-3 text-slate">
                        No itemised services. Only the total is checked.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
            {order.terms.notes && (
              <>
                <h2 className="mt-4 text-[14px] font-bold">Notes</h2>
                <p className="mt-0.5 whitespace-pre-line text-[13px]">{order.terms.notes}</p>
              </>
            )}
          </section>

          <section className="panel p-4" aria-labelledby="rules">
            <h2 id="rules" className="text-[16px] font-bold">
              Rules every invoice must meet
            </h2>
            <dl className="mt-2 divide-y divide-rule text-[13px]">
              {rules(order).map(([name, words]) => (
                <div key={name} className="grid grid-cols-[88px_minmax(0,1fr)] gap-3 py-2">
                  <dt className="font-medium">{name}</dt>
                  <dd>{words}</dd>
                </div>
              ))}
            </dl>
          </section>
        </div>

        <div className="space-y-3">
          {from && <Against order={order} invoice={from} />}
          <section aria-labelledby="against-it" className="panel p-4">
            <h2 id="against-it" className="text-[14px] font-bold">
              Invoices on this PO
            </h2>
            {order.invoices.length === 0 ? (
              <p className="mt-1 text-[13px] text-slate">None yet.</p>
            ) : (
              <ul className="mt-1 divide-y divide-rule text-[13px]">
                {order.invoices.map((i) => (
                  <li key={i.id} className="flex items-center justify-between gap-2 py-2">
                    <span className="min-w-0">
                      <Link to={`/invoices/${i.id}`} className="block truncate font-medium text-interstate hover:underline">
                        {i.number}
                      </Link>
                      <span className="text-[12px] text-slate">{i.counted ? COUNTED[i.counted] : "Not counted"}</span>
                    </span>
                    <StatusPill status={i.counted === "paid" ? "paid" : i.status} />
                    <span className="money">{money(i.amount)}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section aria-labelledby="history" className="panel p-4">
            <h2 id="history" className="flex items-center gap-2 text-[14px] font-bold">
              <History size={15} aria-hidden /> Changes
            </h2>
            {order.history.length === 0 && <p className="mt-1 text-[13px] text-slate">No changes recorded.</p>}
            <ul className="mt-1 divide-y divide-rule text-[12px]">
              {order.history.map((h, i) => (
                <li key={i} className="py-1.5">
                  <span className="font-medium">{ACTIONS[h.action] ?? h.action}</span> by {h.actor}
                  <span className="money block text-slate">
                    {when(h.at)}. {h.reason}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>
    </div>
  );
}
