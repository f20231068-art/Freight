import { FileText } from "lucide-react";
import { day, money } from "../format";
import { useStore } from "../store";
import type { Balance } from "../types";
import { PoBalance } from "./PoPanels";
import { PoLink } from "./PoLink";

/** What a PO agreed, beside the invoice that is being checked against it. */
export function PoCovers({ po, from, balance }: { po: string; from: string; balance: Balance | null }) {
  const order = useStore().pos.find((p) => p.po === po);
  if (!order) return null;
  return (
    <section aria-label={`What ${po} covers`} className="panel p-4">
      <div className="flex items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-section font-bold">
          <FileText size={16} strokeWidth={1.75} aria-hidden />
          What {po} covers
        </h2>
        <span className="text-body">
          <PoLink po={po} from={from} label="Open PO" />
        </span>
      </div>
      <p className="mt-0.5 text-meta text-slate">
        {order.validTill ? `Valid ${day(order.validFrom)} to ${day(order.validTill)}` : "No end date"}
        {order.refs.length > 0 && `, for ${order.refs.join(", ")}`}
      </p>
      {!balance && (
        <p className="money text-meta text-slate">
          {money(order.available)} left of {money(order.approved)}
        </p>
      )}
      <ul className="mt-2 divide-y divide-rule text-body">
        {order.lines.map((line) => (
          <li key={line.no} className="flex justify-between gap-3 py-1.5">
            <span>{line.description}</span>
            <span className="money whitespace-nowrap text-slate">
              {line.rate ? `${money(line.rate)}${line.unit ? ` per ${line.unit}` : ""}` : "No fixed rate"}
            </span>
          </li>
        ))}
        {order.extras.length > 0 && (
          <li className="py-1.5 text-slate">Extras allowed: {order.extras.join(", ").replaceAll("_", " ")}</li>
        )}
      </ul>
      {balance && <PoBalance balance={balance} />}
    </section>
  );
}
