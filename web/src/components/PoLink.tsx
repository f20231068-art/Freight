import { ExternalLink } from "lucide-react";

/** Every PO number opens its details in a new tab, so the invoice stays where it is. */
export function PoLink({ po, from, label }: { po: string; from?: string; label?: string }) {
  return (
    <a
      href={`/purchase-orders/${po}${from ? `?invoice=${from}` : ""}`}
      target="_blank"
      rel="noopener"
      title={`Open ${po} in a new tab`}
      className="inline-flex items-center gap-1 whitespace-nowrap font-medium text-interstate underline-offset-2 hover:underline"
    >
      {label ?? po}
      <ExternalLink size={12} strokeWidth={2} aria-hidden />
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  );
}
