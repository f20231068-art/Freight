import { Filter, RotateCcw } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { useFilters } from "../filters";
import { useStore } from "../store";
import type { Status } from "../types";
import { STATUS } from "./StatusPill";

const STATUSES: Status[] = ["ready", "processing", "review", "exception", "failed", "held", "approved", "paid", "rejected", "duplicate", "superseded"];

export function FilterMenu() {
  const { invoices, pos } = useStore();
  const { filters, set, reset, active } = useFilters();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const vendors = [...new Set([...invoices.map((i) => i.vendor), ...pos.map((p) => p.vendor)])].sort();

  useEffect(() => {
    if (!open) return;
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !root.current?.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener("keydown", close);
    window.addEventListener("pointerdown", close);
    return () => {
      window.removeEventListener("keydown", close);
      window.removeEventListener("pointerdown", close);
    };
  }, [open]);

  const input = (key: "from" | "to" | "min" | "max", label: string, type: string) => (
    <label className="block text-[12px] text-slate">
      {label}
      <input type={type} inputMode={type === "number" ? "decimal" : undefined} className="input mt-0.5 w-full text-ink" value={filters[key]} onChange={(e) => set({ [key]: e.target.value })} />
    </label>
  );

  return (
    <>
      <button className="btn max-sm:px-2" onClick={reset} disabled={!active} title="Reset filters">
        <RotateCcw size={15} aria-hidden />
        <span className="max-md:sr-only">Reset filters</span>
      </button>
      <div ref={root} className="relative">
        <button className={`btn max-sm:px-2 ${active ? "border-interstate text-interstate" : ""}`} aria-expanded={open} aria-haspopup="dialog" onClick={() => setOpen(!open)}>
          <Filter size={15} aria-hidden />
          <span className="max-sm:sr-only">Filter</span>
          {active > 0 && <span className="money rounded-full bg-interstate px-1.5 text-[11px] text-white">{active}</span>}
        </button>
        <AnimatePresence>
          {open && (
            <motion.div
              role="dialog"
              aria-label="Filters"
              initial={{ opacity: 0, y: -4 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -4 }}
              className="z-40 max-h-[75vh] overflow-y-auto rounded-panel bg-paper p-3 shadow-float max-sm:fixed max-sm:inset-x-2 max-sm:top-15 sm:absolute sm:right-0 sm:top-full sm:mt-1.5 sm:w-80"
            >
              <fieldset>
                <legend className="mb-1 text-[13px] font-semibold">Status</legend>
                <div className="grid grid-cols-2 gap-x-2">
                  {STATUSES.map((status) => (
                    <label key={status} className="flex items-center gap-2 py-1 text-[13px] pointer-coarse:py-2.5">
                      <input
                        type="checkbox"
                        className="size-4 accent-interstate"
                        checked={filters.statuses.includes(status)}
                        onChange={(e) => set({ statuses: e.target.checked ? [...filters.statuses, status] : filters.statuses.filter((s) => s !== status) })}
                      />
                      {STATUS[status].word}
                    </label>
                  ))}
                </div>
              </fieldset>
              <label className="mt-2 block text-[12px] text-slate">
                Vendor
                <select className="input mt-0.5 w-full text-ink" value={filters.vendor} onChange={(e) => set({ vendor: e.target.value })}>
                  <option value="">All vendors</option>
                  {vendors.map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
              </label>
              <label className="mt-2 block text-[12px] text-slate">
                Purchase order
                <select className="input mt-0.5 w-full text-ink" value={filters.po} onChange={(e) => set({ po: e.target.value })}>
                  <option value="">All purchase orders</option>
                  {pos.map((p) => (
                    <option key={p.po}>{p.po}</option>
                  ))}
                </select>
              </label>
              <div className="mt-2 grid grid-cols-2 gap-2">
                {input("from", "Received from", "date")}
                {input("to", "Received to", "date")}
                {input("min", "Amount from", "number")}
                {input("max", "Amount to", "number")}
              </div>
              <p className="mt-2 text-[12px] text-slate">Applies to every list. Purchase orders use vendor, PO and amount.</p>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </>
  );
}
