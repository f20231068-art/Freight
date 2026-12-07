import { ArrowLeft, Check, Printer, TriangleAlert } from "lucide-react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { StatusPill } from "../components/StatusPill";
import { day, isNegative, money, percent, subtractMoney } from "../format";
import { PURCHASE_ORDERS, useStore } from "../store";
import type { Invoice, PurchaseOrder } from "../types";

function Usage({ order }: { order: PurchaseOrder }) {
  const used = percent(subtractMoney(order.approved, order.available), order.approved);
  return (
    <span className="block h-1.5 w-full overflow-hidden rounded-full bg-dock" title={`${Math.round(used)}% used`}>
      <span
        className={`block h-full rounded-full ${used > 100 ? "bg-stop" : used >= 80 ? "bg-need" : "bg-ok"}`}
        style={{ width: `${used}%` }}
      />
    </span>
  );
}

const state = (order: PurchaseOrder) =>
  order.ended ? "Past its end date" : Number(order.billed) === 0 ? "Open" : "Partly billed";

export function PurchaseOrders() {
  const [params] = useSearchParams();
  const query = (params.get("q") ?? "").toLowerCase();
  const rows = PURCHASE_ORDERS.filter((p) => `${p.po} ${p.vendor}`.toLowerCase().includes(query));
  const grid =
    "lg:grid lg:grid-cols-[96px_minmax(140px,1.4fr)_110px_110px_130px_minmax(100px,1fr)_130px] lg:items-center lg:gap-x-3";

  return (
    <div className="px-3 py-4 sm:px-5 sm:py-5">
      <h1 className="text-[28px] font-bold leading-tight">Purchase orders</h1>
      <p className="mt-0.5 text-slate">What was agreed, what has been billed and what is left.</p>
      <div className="panel mt-4 overflow-hidden">
        <div className={`hidden border-b border-rule px-4 py-2 text-[12px] text-slate ${grid}`} aria-hidden>
          <span>PO</span>
          <span>Vendor</span>
          <span className="text-right">Approved</span>
          <span className="text-right">Billed</span>
          <span className="text-right">Available</span>
          <span>Used</span>
          <span>Status</span>
        </div>
        {rows.length === 0 && <p className="px-4 py-10 text-center">No purchase order matches your search.</p>}
        <ul>
          {rows.map((order) => (
            <li
              key={order.po}
              className={`grid grid-cols-2 gap-x-3 gap-y-1 border-b border-rule px-4 py-3 text-[13px] last:border-b-0 hover:bg-dock ${grid}`}
            >
              <Link to={`/purchase-orders/${order.po}`} className="font-semibold text-interstate hover:underline">
                {order.po}
              </Link>
              <span className="truncate max-lg:text-right">{order.vendor}</span>
              <span className="money text-right max-lg:hidden">{money(order.approved)}</span>
              <span className="money text-right max-lg:hidden">{money(order.billed)}</span>
              <span className="money font-medium lg:text-right">{money(order.available)} left</span>
              <span className="self-center">
                <Usage order={order} />
              </span>
              <span className={order.ended ? "text-need" : "text-slate"}>{state(order)}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

/** The invoice's charges beside what the PO agreed for each. */
function Against({ order, invoice }: { order: PurchaseOrder; invoice: Invoice }) {
  const outcome = invoice.outcomes?.[order.po];
  const lines = outcome?.lines ?? (invoice.po === order.po ? invoice.lines : null);
  return (
    <section aria-labelledby="against" className="panel p-4">
      <h2 id="against" className="text-[16px] font-bold">
        Compared with {invoice.number ?? invoice.file}
      </h2>
      <p className="money text-[13px] text-slate">
        {invoice.vendor}, {money(invoice.amount)}
        {invoice.amount && ` against ${money(order.available)} available`}
      </p>
      {!lines ? (
        <p className="mt-2 text-[13px]">This invoice has not been matched to {order.po} line by line.</p>
      ) : (
        <table className="money mt-3 w-full text-[13px]">
          <thead>
            <tr className="border-b border-edge text-left text-[12px] text-slate">
              <th className="py-1.5 font-medium">Billed on the invoice</th>
              <th className="py-1.5 pl-3 text-right font-medium">Amount</th>
              <th className="py-1.5 pl-3 font-medium">On this PO</th>
            </tr>
          </thead>
          <tbody>
            {lines.map((line) => {
              const agreed = order.lines.find((l) => l.no === line.poLine);
              const good = line.onPo === "matched" || line.onPo === "type_allowed";
              return (
                <tr key={line.description} className="border-b border-rule align-top">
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
      {invoice.amount && isNegative(subtractMoney(order.available, invoice.amount)) && (
        <p className="mt-3 rounded-control bg-need-tint px-3 py-2 text-[13px] text-need">
          The invoice is {money(subtractMoney(invoice.amount, order.available))} more than this PO has left.
        </p>
      )}
    </section>
  );
}

export function PurchaseOrderPage() {
  const { po } = useParams();
  const [params] = useSearchParams();
  const { invoices } = useStore();
  const order = PURCHASE_ORDERS.find((p) => p.po === po);

  if (!order)
    return (
      <div className="p-5">
        <h1 className="text-[20px] font-bold">No purchase order {po}</h1>
        <Link to="/purchase-orders" className="btn mt-3">
          All purchase orders
        </Link>
      </div>
    );

  const from = invoices.find((i) => i.id === params.get("invoice"));
  const related = invoices.filter((i) => i.po === order.po || i.candidates?.includes(order.po));
  const balance: [string, string][] = [
    ["Approved", order.approved],
    ["Billed", order.billed],
    ["Reserved", order.reserved],
    ["Available", order.available],
  ];

  return (
    <div className="px-3 py-4 sm:px-5">
      <div className="flex flex-wrap items-center gap-3 print:hidden">
        <Link to="/purchase-orders" className="btn btn-sm">
          <ArrowLeft size={14} aria-hidden /> Purchase orders
        </Link>
        <h1 className="text-[20px] font-bold">{order.po}</h1>
        <span className={`text-[13px] ${order.ended ? "text-need" : "text-slate"}`}>{state(order)}</span>
        <button className="btn btn-sm ml-auto" onClick={() => window.print()}>
          <Printer size={14} aria-hidden /> Print
        </button>
      </div>

      <div className="mt-3 grid items-start gap-3 xl:grid-cols-[minmax(0,1fr)_420px]">
        <article aria-label="Purchase order document" className="border border-rule bg-paper p-6 text-[13px] sm:p-10">
          <header className="flex flex-wrap justify-between gap-4 border-b-2 border-ink pb-4">
            <div>
              <p className="font-display text-[20px] font-extrabold">Purchase order</p>
              <p className="mt-1">Meridian Foods, Procurement</p>
            </div>
            <dl className="money grid grid-cols-[auto_auto] content-start gap-x-4 gap-y-0.5">
              <dt className="text-slate">PO number</dt>
              <dd className="font-semibold">{order.po}</dd>
              <dt className="text-slate">Vendor</dt>
              <dd className="font-semibold">{order.vendor}</dd>
              <dt className="text-slate">Valid from</dt>
              <dd>{day(order.validFrom)}</dd>
              <dt className="text-slate">Valid till</dt>
              <dd>{day(order.validTill)}</dd>
              {order.refs.length > 0 && (
                <>
                  <dt className="text-slate">Shipment</dt>
                  <dd>{order.refs.join(", ")}</dd>
                </>
              )}
            </dl>
          </header>

          <table className="money mt-6 w-full">
            <thead>
              <tr className="border-b border-edge text-left text-[12px] text-slate">
                <th className="py-1.5 pr-3 font-medium">Line</th>
                <th className="py-1.5 font-medium">Agreed service</th>
                <th className="py-1.5 pl-3 text-right font-medium">Unit</th>
                <th className="py-1.5 pl-3 text-right font-medium">Rate</th>
              </tr>
            </thead>
            <tbody>
              {order.lines.map((line) => (
                <tr key={line.no} className="border-b border-rule">
                  <td className="py-2">{line.no}</td>
                  <td className="py-2">{line.description}</td>
                  <td className="py-2 pl-3 text-right">{line.unit ?? ""}</td>
                  <td className="py-2 pl-3 text-right">{line.rate ? money(line.rate) : "Not fixed"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="money mt-4 flex justify-end gap-6">
            <span className="text-slate">Approved amount ({order.currency})</span>
            <span className="font-display text-[20px] font-bold">{money(order.approved)}</span>
          </p>

          <h2 className="mt-8 text-[14px] font-bold">Terms</h2>
          <ul className="mt-1 list-disc space-y-1 pl-5">
            <li>
              A billed rate may {order.rateCeilingOnly ? "be at most" : "differ by at most"} {order.rateThreshold}%
              {order.rateCeilingOnly ? " above" : " from"} the agreed rate.
            </li>
            <li>Over the balance by up to {money(order.tolerance)} is allowed without review.</li>
            <li>
              Extra charges allowed: {order.extras.length ? order.extras.join(", ").replaceAll("_", " ") : "none listed"}
              .
            </li>
            <li>Amounts are compared {order.basis === "gross" ? "including" : "before"} tax.</li>
          </ul>
          <p className="mt-10 text-[12px] text-slate">Sample document, drawn from the PO record.</p>
        </article>

        <div className="space-y-3 print:hidden">
          {from && <Against order={order} invoice={from} />}
          <section aria-labelledby="money" className="panel p-4">
            <h2 id="money" className="text-[14px] font-bold">
              Balance
            </h2>
            <div className="mt-2">
              <Usage order={order} />
            </div>
            <dl className="money mt-3 space-y-1 text-[13px]">
              {balance.map(([name, value]) => (
                <div key={name} className="flex justify-between">
                  <dt className="text-slate">{name}</dt>
                  <dd className={name === "Available" ? "font-semibold" : ""}>{money(value)}</dd>
                </div>
              ))}
            </dl>
          </section>
          <section aria-labelledby="against-it" className="panel p-4">
            <h2 id="against-it" className="text-[14px] font-bold">
              Invoices for this PO
            </h2>
            {related.length === 0 ? (
              <p className="mt-1 text-[13px] text-slate">None in the current list.</p>
            ) : (
              <ul className="mt-1 divide-y divide-rule text-[13px]">
                {related.map((i) => (
                  <li key={i.id} className="flex items-center justify-between gap-2 py-2">
                    <span>
                      <Link to={`/invoices/${i.id}`} className="font-medium text-interstate hover:underline">
                        {i.number ?? i.file}
                      </Link>
                      {i.po !== order.po && <span className="block text-[12px] text-slate">Possible match</span>}
                    </span>
                    <StatusPill status={i.status} />
                    <span className="money">{money(i.amount)}</span>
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
