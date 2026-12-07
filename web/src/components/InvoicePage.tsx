import { FileText, Minus, Plus } from "lucide-react";
import { useState } from "react";
import type { ReactNode } from "react";
import { money } from "../format";
import type { Invoice } from "../types";

interface Props {
  invoice: Invoice;
  active: string | null;
  onPick: (key: string) => void;
}

const WHERE: Record<string, string> = {
  vendor: "top left",
  number: "top right",
  date: "top right",
  po: "top right",
  ref: "above the charges",
  total: "bottom right",
  currency: "bottom right",
};

/** The invoice page with the source of the chosen value highlighted. */
export function InvoicePage({ invoice, active, onPick }: Props) {
  const [zoom, setZoom] = useState(100);
  const value = (key: string) => invoice.fields.find((f) => f.key === key)?.value ?? null;
  const label = invoice.fields.find((f) => f.key === active)?.label;

  if (invoice.local)
    return (
      <div className="panel flex flex-col items-center gap-2 px-6 py-16 text-center">
        <FileText size={24} strokeWidth={1.5} className="text-slate" aria-hidden />
        <p className="font-medium">{invoice.file}</p>
        <p className="text-slate">Page preview arrives with the processing service.</p>
      </div>
    );

  const mark = (key: string, children: ReactNode) => (
    <button
      type="button"
      onClick={() => onPick(key)}
      aria-pressed={active === key}
      title={invoice.fields.find((f) => f.key === key)?.label}
      className={`-mx-1 rounded-[3px] px-1 text-left transition-[background-color,box-shadow] duration-200 ${
        active === key
          ? "bg-interstate-tint shadow-[0_0_0_2px_var(--color-interstate)]"
          : "hover:bg-interstate-tint"
      }`}
    >
      {children}
    </button>
  );

  return (
    <div>
      <div className="mb-2 flex items-center justify-between gap-2 text-[12px] text-slate">
        <span className="truncate">Sample page, drawn from the sample values. {invoice.file}</span>
        <span className="flex shrink-0 items-center gap-1">
          <button className="btn btn-sm px-2" aria-label="Zoom out" disabled={zoom <= 80} onClick={() => setZoom(zoom - 10)}>
            <Minus size={13} aria-hidden />
          </button>
          <span className="money w-10 text-center">{zoom}%</span>
          <button className="btn btn-sm px-2" aria-label="Zoom in" disabled={zoom >= 150} onClick={() => setZoom(zoom + 10)}>
            <Plus size={13} aria-hidden />
          </button>
        </span>
      </div>

      <div className="overflow-auto">
        <article
          style={{ zoom: zoom / 100 }}
          className="mx-auto min-h-[640px] max-w-[620px] border border-rule bg-paper p-7 text-[13px] sm:p-10"
        >
          <header className="flex flex-wrap items-start justify-between gap-4 border-b-2 border-ink pb-4">
            <div>
              <p className="font-display text-[20px] font-extrabold">{mark("vendor", invoice.vendor)}</p>
              <p className="mt-1 text-[12px] text-slate">Bill to: Meridian Foods, Accounts Payable</p>
            </div>
            <dl className="grid grid-cols-[auto_auto] gap-x-3 gap-y-0.5 text-[12px]">
              <dt className="text-slate">Invoice no.</dt>
              <dd className="font-semibold">{value("number") ? mark("number", value("number")) : "—"}</dd>
              <dt className="text-slate">Date</dt>
              <dd>{value("date") ? mark("date", value("date")) : "—"}</dd>
              {value("po") && (
                <>
                  <dt className="text-slate">PO</dt>
                  <dd>{mark("po", value("po"))}</dd>
                </>
              )}
            </dl>
          </header>

          {value("ref") && <p className="mt-4 text-[12px]">Shipment: {mark("ref", value("ref"))}</p>}

          <table className="mt-6 w-full border-collapse">
            <thead>
              <tr className="border-b border-edge text-left text-[12px] text-slate">
                <th className="py-1.5 font-medium">Charge</th>
                <th className="py-1.5 pl-3 text-right font-medium">Qty</th>
                <th className="py-1.5 pl-3 text-right font-medium">Rate</th>
                <th className="py-1.5 pl-3 text-right font-medium">Amount</th>
              </tr>
            </thead>
            <tbody className="money">
              {invoice.lines.map((line) => (
                <tr key={line.description} className="border-b border-rule">
                  <td className="py-2 pr-2">{line.description}</td>
                  <td className="py-2 pl-3 text-right">{line.qty ?? ""}</td>
                  <td className="py-2 pl-3 text-right">{line.rate ? money(line.rate) : ""}</td>
                  <td className="py-2 pl-3 text-right">{money(line.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <div className="mt-5 flex justify-end">
            <p className="flex items-baseline gap-6">
              <span className="text-slate">Total {mark("currency", "USD")}</span>
              <span className={`money font-display text-[20px] font-bold ${invoice.fields.some((f) => f.key === "total" && f.check) ? "opacity-35 blur-[0.6px]" : ""}`}>
                {mark("total", value("total"))}
              </span>
            </p>
          </div>
          <p className="mt-16 text-[12px] text-slate">Payment due 30 days from invoice date.</p>
        </article>
      </div>
      <p className="sr-only" aria-live="polite">
        {label ? `${label} is highlighted on page 1, ${WHERE[active!] ?? ""}` : ""}
      </p>
    </div>
  );
}
