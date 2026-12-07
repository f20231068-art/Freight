export type Status =
  | "ready"
  | "processing"
  | "approved"
  | "review"
  | "exception"
  | "rejected"
  | "duplicate";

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
  candidates?: string[];
  /** Result of processing a ready invoice. */
  outcome?: Outcome;
  /** Result per PO when a person has to pick one. */
  outcomes?: Record<string, Outcome>;
  /** True for files added in this browser session. */
  local?: boolean;
}
