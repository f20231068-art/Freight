import { createContext, useCallback, useContext, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import sample from "./sample/data.json";
import type { Action, Group, Invoice, Outcome, PurchaseOrder } from "./types";

export interface Toast {
  id: number;
  text: string;
  undo?: () => void;
}

interface Store {
  invoices: Invoice[];
  groups: Group[];
  /** Settle a duplicate group, or send it to a second approver. With Undo. */
  resolve: (groupId: string, action: Action, reason: string, note: string) => void;
  toast: Toast | null;
  dismissToast: () => void;
  notify: (text: string, undo?: () => void) => void;
  /** Apply a decision, with Undo. Sample data only: nothing is saved. */
  decide: (id: string, change: Partial<Invoice>, message: string) => void;
  /** Play a run from stage `from`, ending in `outcome`. */
  run: (id: string, outcome: Outcome, from: number, quiet?: boolean) => void;
  addFiles: (files: File[]) => void;
}

export const PURCHASE_ORDERS = sample.pos as unknown as PurchaseOrder[];

const Context = createContext<Store | null>(null);
const STEP_MS = 330;
const PO_STAGE = 10;

export function StoreProvider({ children }: { children: ReactNode }) {
  const [invoices, setInvoices] = useState(() =>
    [...(sample.invoices as unknown as Invoice[])].sort((a, b) => b.received.localeCompare(a.received)),
  );
  const [groups, setGroups] = useState(sample.groups as unknown as Group[]);
  const [toast, setToast] = useState<Toast | null>(null);
  /** Pending steps of a playing run, so Undo can stop it. */
  const runs = useRef(new Map<string, number[]>());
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
    (id: string, outcome: Outcome, from: number, quiet = false) => {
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
      const steps: number[] = [];
      runs.current.set(id, steps);
      for (let stage = from; stage <= total; stage += 1) {
        const step = () => {
          if (stage < total) return at(stage);
          const approved = outcome.status === "approved";
          patch(id, (i) => ({
            ...i,
            ...outcome,
            rules: outcome.rules,
            approvedAt: approved ? new Date().toISOString() : null,
            approvedBy: approved ? (outcome.by ?? "Automatic") : null,
          }));
          if (!quiet) notify(approved ? `Approved on ${outcome.po}` : outcome.reason);
        };
        steps.push(window.setTimeout(step, (stage - from) * STEP_MS));
      }
    },
    [notify, patch],
  );

  const resolve = useCallback(
    (groupId: string, action: Action, reason: string, note: string) => {
      const group = groups.find((g) => g.id === groupId);
      const option = group?.options.find((o) => o.action === action);
      if (!group || !option) return;
      const before = invoices.filter((i) => group.members.some((m) => m.id === i.id));
      const waiting = option.secondApprover.length > 0;
      setGroups((all) =>
        all.map((g) => (g.id === groupId ? { ...g, decision: { action, reason, note, waiting } } : g)),
      );

      if (!waiting) {
        for (const member of before) {
          const fate = option.fate[member.id];
          const other = before.find((i) => i.id !== member.id)?.number ?? "the other invoice";
          const outcome = option.outcomes[member.id];
          if (fate === "rerun" && outcome) {
            run(member.id, { ...outcome, by: "Priya" }, PO_STAGE, true);
          } else if (fate === "superseded" || fate === "duplicate" || fate === "rejected") {
            const headline = {
              superseded: `Superseded by ${other}`,
              duplicate: `Closed: duplicate of ${other}`,
              rejected: "Rejected: vendor asked for one clean invoice",
            }[fate];
            patch(member.id, (i) => ({
              ...i,
              status: fate,
              headline,
              reason: headline,
              why: `Priya: ${reason.toLowerCase()}.`,
              suggested: null,
              rules: [],
              approvedAt: null,
              approvedBy: null,
            }));
          }
        }
      }

      notify(waiting ? `${groupId} sent for approval` : `${groupId} settled`, () => {
        for (const member of before) {
          runs.current.get(member.id)?.forEach(window.clearTimeout);
          patch(member.id, () => member);
        }
        setGroups((all) => all.map((g) => (g.id === groupId ? group : g)));
        notify("Undone");
      });
    },
    [groups, invoices, notify, patch, run],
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
        approvedAt: null,
        approvedBy: null,
        paidAt: null,
      }));
      setInvoices((all) => [...added, ...all]);
      notify(`${added.length} ${added.length === 1 ? "file" : "files"} added to the Inbox`);
    },
    [notify],
  );

  const value = useMemo(
    () => ({ invoices, groups, toast, dismissToast, notify, decide, run, resolve, addFiles }),
    [invoices, groups, toast, dismissToast, notify, decide, run, resolve, addFiles],
  );
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useStore(): Store {
  const store = useContext(Context);
  if (!store) throw new Error("StoreProvider is missing");
  return store;
}
