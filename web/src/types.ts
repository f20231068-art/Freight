export type Status =
  | "ready"
  | "processing"
  | "approved"
  | "review"
  | "exception"
  | "rejected"
  | "held"
  | "duplicate"
  | "superseded";

export type StageState = "done" | "flagged" | "running" | "waiting";

export interface Stage {
  name: string;
  state: StageState;
  found: string | null;
  ms: number | null;
}

export interface Field {
  key: string;
  label: string;
  value: string | null;
  confidence: number | null;
  check: boolean;
}

export interface Line {
  description: string;
  type: string;
  qty: string | null;
  rate: string | null;
  amount: string;
  onPo: "matched" | "type_allowed" | "uncovered" | "unverified" | null;
  /** The PO line it was matched to. */
  poLine: number | null;
}

export interface Rule {
  id: string;
  text: string;
  field: string;
}

export interface Criterion {
  key: string;
  earned: string;
  possible: number;
  detail: string;
}

export interface Allocation {
  po: string;
  score: number;
  blocker: string | null;
  criteria: Criterion[];
}

export interface Balance {
  po: string;
  approved: string;
  billed: string;
  reserved: string;
  available: string;
  invoice: string;
  after: string;
}

/** What an invoice looks like after a run. */
export interface Outcome {
  status: Status;
  po: string | null;
  poMethod: string | null;
  reason: string;
  headline: string;
  why: string;
  suggested: string | null;
  rules: Rule[];
  balance: Balance | null;
  lines: Line[];
  stages: Stage[];
  /** The person whose choice led to this run, if any. */
  by?: string;
}

export interface Invoice extends Outcome {
  id: string;
  file: string;
  vendor: string;
  number: string | null;
  issued: string | null;
  received: string;
  uploadedBy: string;
  amount: string | null;
  fields: Field[];
  allocation: Allocation[];
  vendorNote: string | null;
  group: string | null;
  approvedAt: string | null;
  /** "Automatic", or the person who approved it. */
  approvedBy: string | null;
  paidAt: string | null;
  candidates?: string[];
  /** Result of processing a ready invoice. */
  outcome?: Outcome;
  /** Result per PO when a person has to pick one. */
  outcomes?: Record<string, Outcome>;
  /** True for files added in this browser session. */
  local?: boolean;
}

export type Action = "keep_newer" | "keep_older" | "pay_difference" | "keep_both" | "discard_all";
export type Fate = "rerun" | "superseded" | "duplicate" | "rejected" | "paid" | "difference";

export interface GroupOption {
  action: Action;
  /** Reasons a second person is needed. Empty when one person may decide. */
  secondApprover: string[];
  effects: string[];
  fate: Record<string, Fate>;
  outcomes: Record<string, Outcome>;
}

/** Look-alike invoices held together until someone chooses. */
export interface Group {
  id: string;
  vendor: string;
  label: "certain" | "probable" | "possible";
  score: number;
  rules: string[];
  note: string;
  difference: string;
  /** Earlier first. */
  members: { id: string; was: string; locked: boolean }[];
  signals: { key: string; label: string; earned: number; possible: number; available: boolean; detail: string }[];
  diff: { status: "same" | "changed" | "added" | "removed"; description: string; older: string | null; newer: string | null }[];
  sameFields: string[];
  differentFields: string[];
  suggestion: { action: Action | null; why: string };
  options: GroupOption[];
  decision?: { action: Action; reason: string; note: string; waiting: boolean };
}

export interface PurchaseOrder {
  po: string;
  vendor: string;
  currency: string;
  approved: string;
  billed: string;
  reserved: string;
  available: string;
  validFrom: string | null;
  validTill: string | null;
  ended: boolean;
  basis: string;
  tolerance: string;
  rateThreshold: string;
  rateCeilingOnly: boolean;
  refs: string[];
  lines: { no: number; description: string; unit: string | null; rate: string | null }[];
  extras: string[];
}
