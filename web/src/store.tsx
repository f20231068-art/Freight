import { createContext, useCallback, useContext, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import sample from "./sample/data.json";
import type { Invoice, Outcome } from "./types";

export interface Toast {
  id: number;
  text: string;
  undo?: () => void;
}

interface Store {
  invoices: Invoice[];
  toast: Toast | null;
  dismissToast: () => void;
  notify: (text: string, undo?: () => void) => void;
  /** Apply a decision, with Undo. Sample data only: nothing is saved. */
  decide: (id: string, change: Partial<Invoice>, message: string) => void;
  /** Play a run from stage `from`, ending in `outcome`. */
  run: (id: string, outcome: Outcome, from: number) => void;
  addFiles: (files: File[]) => void;
}

const Context = createContext<Store | null>(null);
const STEP_MS = 330;

export function StoreProvider({ children }: { children: ReactNode }) {
  const [invoices, setInvoices] = useState(() =>
    [...(sample.invoices as unknown as Invoice[])].sort((a, b) => b.received.localeCompare(a.received)),
  );
  const [toast, setToast] = useState<Toast | null>(null);
  const timer = useRef<number>(undefined);

  const dismissToast = useCallback(() => setToast(null), []);

  const notify = useCallback((text: string, undo?: () => void) => {
    window.clearTimeout(timer.current);
    setToast({ id: Date.now(), text, undo });
    timer.current = window.setTimeout(() => setToast(null), 10_000);
  }, []);

  const patch = useCallback((id: string, change: (invoice: Invoice) => Invoice) => {
    setInvoices((all) => all.map((i) => (i.id === id ? change(i) : i)));
  }, []);

  const decide = useCallback(
    (id: string, change: Partial<Invoice>, message: string) => {
      const before = invoices.find((i) => i.id === id);
      if (!before) return;
      patch(id, (i) => ({ ...i, ...change }));
      notify(message, () => {
        patch(id, () => before);
        notify("Undone");
      });
    },
    [invoices, notify, patch],
  );

  const run = useCallback(
    (id: string, outcome: Outcome, from: number) => {
      const at = (stage: number) =>
        patch(id, (i) => ({
          ...i,
          status: "processing",
          reason: `Stage ${stage + 1} of ${outcome.stages.length}`,
          stages: outcome.stages.map((s, n) =>
            n < stage ? s : { ...s, state: n === stage ? "running" : "waiting", found: null, ms: null },
          ),
        }));
      const total = outcome.stages.length;
      for (let stage = from; stage <= total; stage += 1) {
        window.setTimeout(
          () => {
            if (stage < total) return at(stage);
            patch(id, (i) => ({ ...i, ...outcome }));
            notify(outcome.status === "approved" ? `Approved on ${outcome.po}` : outcome.reason);
          },
          (stage - from) * STEP_MS,
        );
      }
    },
    [notify, patch],
  );

  const addFiles = useCallback(
    (files: File[]) => {
      const added: Invoice[] = files.map((file, n) => ({
        id: `local-${Date.now()}-${n}`,
        local: true,
        file: file.name,
        vendor: file.name,
        number: null,
        issued: null,
        received: new Date().toISOString(),
        uploadedBy: "Priya",
        amount: null,
        status: "ready",
        po: null,
        poMethod: null,
        reason: "Processing is not connected yet",
        headline: "Ready to process",
        why: "This file was added in your browser. It has not been read or sent anywhere.",
        suggested: null,
        rules: [],
        balance: null,
        lines: [],
        stages: sample.invoices[0].stages.map((s: { name: string }, i: number) => ({
          name: s.name,
          state: i === 0 ? "done" : "waiting",
          found: null,
          ms: null,
        })),
        fields: [],
        allocation: [],
        vendorNote: null,
        group: null,
      }));
      setInvoices((all) => [...added, ...all]);
      notify(`${added.length} ${added.length === 1 ? "file" : "files"} added to the Inbox`);
    },
    [notify],
  );

  const value = useMemo(
    () => ({ invoices, toast, dismissToast, notify, decide, run, addFiles }),
    [invoices, toast, dismissToast, notify, decide, run, addFiles],
  );
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useStore(): Store {
  const store = useContext(Context);
  if (!store) throw new Error("StoreProvider is missing");
  return store;
}
