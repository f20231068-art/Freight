export type Status =
  | "ready"
  | "processing"
  | "approved"
  | "paid"
  | "review"
  | "exception"
  | "failed"
  | "rejected"
  | "held"
  | "duplicate"
  | "superseded"
  | "deleted";

export type StageState = "done" | "flagged" | "running" | "waiting";

export interface Stage {
  name: string;
  state: StageState;
  found: string | null;
  ms: number | null;
}

export interface Field {
  key: string;
  /** The name the server edits it by. */
  name: string;
  label: string;
  value: string | null;
  /** As read, for editing. */
  raw: string | null;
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

export interface Invoice {
  id: string;
  file: string;
  vendor: string;
  vendorKnown: boolean;
  number: string | null;
  issued: string | null;
  received: string;
  channel: "email" | "upload";
  /** For mail, the sender's address. */
  uploadedBy: string;
  amount: string | null;
  /** Sales tax as read, and the amount before tax that is compared with the PO. */
  tax: string | null;
  beforeTax: string | null;
  status: Status;
  po: string | null;
  poMethod: string | null;
  reason: string;
  headline: string;
  why: string;
  suggested: string | null;
  /** Jev's guess at which known vendor an unknown name is. */
  vendorGuess: string | null;
  rules: Rule[];
  balance: Balance | null;
  lines: Line[];
  stages: Stage[];
  fields: Field[];
  allocation: Allocation[];
  candidates: string[];
  vendorNote: string | null;
  group: string | null;
  approvedAt: string | null;
  /** "Automatic", or the person who approved it. */
  approvedBy: string | null;
  approvedAmount: string | null;
  paidAt: string | null;
  rejectedBecause: string | null;
  pages: number | null;
}

export type Action = "keep_newer" | "keep_older" | "pay_difference" | "keep_both" | "discard_all";
export type Fate = "rerun" | "superseded" | "duplicate" | "rejected" | "paid" | "difference";

export interface GroupOption {
  action: Action;
  /** Reasons a second person is needed. Empty when one person may decide. */
  secondApprover: string[];
  effects: string[];
  fate: Record<string, Fate>;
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
  decision?: { action: Action; reason: string; note: string; waiting: boolean; by: string };
}

export interface PoLine {
  no: number | null;
  type: string;
  description: string;
  unit: string | null;
  rate: string | null;
  maxQty: string | null;
  maxAmount: string | null;
}

export interface PurchaseOrder {
  po: string;
  vendor: string;
  currency: string;
  approved: string;
  billed: string;
  /** Cleared: approved and paid. */
  paid: string;
  /** Approved, not yet paid. */
  unpaid: string;
  reserved: string;
  available: string;
  validFrom: string | null;
  validTill: string | null;
  daysLeft: number | null;
  ended: boolean;
  status: "open" | "partially_billed" | "fully_billed" | "closed" | "cancelled" | "expired";
  basis: "net" | "gross";
  tolerance: string;
  tolerancePct: string | null;
  toleranceCap: string | null;
  rateThreshold: string;
  rateCeilingOnly: boolean;
  requiresItemisation: boolean;
  singleShipment: boolean;
  refs: string[];
  extras: string[];
  terms: Partial<Record<TermKey, string>>;
  lines: PoLine[];
  invoices: { id: string; number: string; status: Status; amount: string | null; counted: "paid" | "unpaid" | "held" | "unreserved" | null; date: string | null }[];
  revision: number;
  history: { at: string; actor: string; action: string; reason: string }[];
}

export type TermKey =
  | "issued_on"
  | "buyer_name"
  | "buyer_email"
  | "payment_terms"
  | "freight_terms"
  | "ship_via"
  | "vendor_contact"
  | "ship_from"
  | "ship_to"
  | "description"
  | "notes";

export interface Binned extends Invoice {
  deletedAt: string | null;
  deletedBy: string | null;
  deletedReason: string | null;
  /** What it was before it was deleted. */
  deletedFrom: string | null;
}

export interface State {
  invoices: Invoice[];
  bin: Binned[];
  groups: Group[];
  pos: PurchaseOrder[];
  vendors: string[];
  users: { name: string; role: "analyst" | "lead" | "admin" }[];
  me: string;
  nextPo: string;
  busy: boolean;
  mail: Mail;
}

export interface Mail {
  state: "on" | "off" | "not_connected" | "error";
  address: string | null;
  checkedAt: string | null;
  error: string | null;
  /** Recent attachments that were not invoices. */
  leftOut?: string[];
  everyMinutes?: number;
  choices?: number[];
  nextAt?: string | null;
}
