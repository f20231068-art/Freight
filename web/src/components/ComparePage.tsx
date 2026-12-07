import { money } from "../format";
import type { Group, Invoice } from "../types";

type Side = "older" | "newer";

/**
 * One of the two pages. Values that agree are tinted blue on both, values that differ are
 * amber on both, and a charge only one side has is tagged.
 */
export function ComparePage({ invoice, group, side }: { invoice: Invoice; group: Group; side: Side }) {
  const value = (key: string) => invoice.fields.find((f) => f.key === key)?.value ?? null;
  const mark = (key: string) => {
    const text = value(key) ?? "—";
    if (group.differentFields.includes(key))
      return (
        <mark className="-mx-0.5 rounded-[3px] bg-need-tint px-0.5 text-ink shadow-[inset_0_-2px_0_var(--color-need)]">
          {text}
          <span className="sr-only"> (differs)</span>
        </mark>
      );
    if (group.sameFields.includes(key))
      return (
        <mark className="-mx-0.5 rounded-[3px] bg-interstate-tint px-0.5 text-ink">
          {text}
          <span className="sr-only"> (same on both)</span>
        </mark>
      );
    return text;
  };
  const onlyHere = new Set(
    group.diff.filter((r) => r.status === (side === "newer" ? "added" : "removed")).map((r) => r.description),
  );

  return (
    <article className="h-full border border-rule bg-paper p-4 text-[12px] sm:p-5" aria-label={`Page of ${invoice.number}`}>
      <header className="border-b-2 border-ink pb-3">
        <p className="font-display text-[16px] font-extrabold">{mark("vendor")}</p>
        <p className="text-slate">Bill to: Meridian Foods</p>
        <dl className="mt-2 grid grid-cols-[88px_minmax(0,1fr)] gap-y-0.5">
          <dt className="text-slate">Invoice no.</dt>
          <dd className="font-semibold">{mark("number")}</dd>
          <dt className="text-slate">Date</dt>
          <dd>{mark("date")}</dd>
          {value("po") && (
            <>
              <dt className="text-slate">PO</dt>
              <dd>{mark("po")}</dd>
            </>
          )}
          {value("ref") && (
            <>
              <dt className="text-slate">Shipment</dt>
              <dd>{mark("ref")}</dd>
            </>
          )}
        </dl>
      </header>
      <table className="money mt-2 w-full">
        <thead className="sr-only">
          <tr>
            <th>Charge</th>
            <th>Amount</th>
          </tr>
        </thead>
        <tbody>
          {invoice.lines.map((line) => {
            const extra = onlyHere.has(line.description);
            return (
              <tr key={line.description} className={`border-b border-rule ${extra ? "bg-need-tint" : ""}`}>
                <td className="py-2 pl-1 pr-2">
                  {line.description}
                  {extra && (
                    <span className="ml-1.5 whitespace-nowrap rounded-full border border-need px-1.5 text-[11px] font-semibold text-need">
                      Only on this one
                    </span>
                  )}
                </td>
                <td className="py-2 pr-1 text-right">{money(line.amount)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="money mt-3 flex items-baseline justify-end gap-4">
        <span className="text-slate">Total</span>
        <span className="font-display text-[16px] font-bold">{mark("total")}</span>
      </p>
    </article>
  );
}
