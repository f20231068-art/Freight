import { createContext, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import type { Invoice, PurchaseOrder, Status } from "./types";

export interface Filters {
  statuses: Status[];
  vendor: string;
  po: string;
  /** yyyy-mm-dd, on the day received in the viewer's own time zone. */
  from: string;
  to: string;
  min: string;
  max: string;
}

export const NONE: Filters = { statuses: [], vendor: "", po: "", from: "", to: "", min: "", max: "" };

/** What the pill says: a paid invoice is its own status on screen. */
export const shownStatus = (invoice: Invoice): Status =>
  invoice.status === "approved" && invoice.paidAt ? "paid" : invoice.status;

const localDay = (iso: string) => {
  const d = new Date(iso);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

function inRange(amount: string | null, f: Filters) {
  if (!f.min && !f.max) return true;
  if (amount === null) return false;
  // Comparing only, never adding up.
  const value = Number(amount);
  return (!f.min || value >= Number(f.min)) && (!f.max || value <= Number(f.max));
}

interface Store {
  filters: Filters;
  set: (change: Partial<Filters>) => void;
  reset: () => void;
  /** How many kinds of filter are on. */
  active: number;
  invoice: (invoice: Invoice) => boolean;
  order: (order: PurchaseOrder) => boolean;
}

const Context = createContext<Store | null>(null);

function saved(): Filters {
  try {
    return { ...NONE, ...JSON.parse(sessionStorage.getItem("filters") ?? "{}") };
  } catch {
    return NONE;
  }
}

/** One set of filters that every list obeys. */
export function FilterProvider({ children }: { children: ReactNode }) {
  const [filters, setFilters] = useState<Filters>(saved);
  useEffect(() => sessionStorage.setItem("filters", JSON.stringify(filters)), [filters]);

  const value = useMemo<Store>(() => {
    const f = filters;
    return {
      filters,
      set: (change) => setFilters((old) => ({ ...old, ...change })),
      reset: () => setFilters(NONE),
      active: [f.statuses.length, f.vendor, f.po, f.from || f.to, f.min || f.max].filter(Boolean).length,
      invoice: (i) =>
        (!f.statuses.length || f.statuses.includes(shownStatus(i))) &&
        (!f.vendor || i.vendor === f.vendor) &&
        (!f.po || i.po === f.po || i.candidates.includes(f.po)) &&
        (!f.from || localDay(i.received) >= f.from) &&
        (!f.to || localDay(i.received) <= f.to) &&
        inRange(i.amount, f),
      // A purchase order has no invoice status or received date.
      order: (p) => (!f.vendor || p.vendor === f.vendor) && (!f.po || p.po === f.po) && inRange(p.approved, f),
    };
  }, [filters]);

  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useFilters(): Store {
  const store = useContext(Context);
  if (!store) throw new Error("FilterProvider is missing");
  return store;
}
