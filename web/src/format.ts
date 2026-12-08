const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

/** Money arrives as a decimal string and is formatted without becoming a float. */
export function money(value: string | null): string {
  return value === null ? "—" : usd.format(value as `${number}`);
}

function cents(value: string): bigint {
  const [whole, fraction = ""] = value.replace("-", "").split(".");
  const amount = BigInt(whole) * 100n + BigInt(fraction.padEnd(2, "0").slice(0, 2));
  return value.startsWith("-") ? -amount : amount;
}

function decimal(total: bigint): string {
  const size = total < 0n ? -total : total;
  return `${total < 0n ? "-" : ""}${size / 100n}.${String(size % 100n).padStart(2, "0")}`;
}

export const sumMoney = (values: (string | null)[]) =>
  decimal(values.reduce((sum, v) => (v === null ? sum : sum + cents(v)), 0n));

export const subtractMoney = (a: string, b: string) => decimal(cents(a) - cents(b));

/** A date with no time, such as a PO's end date: never shifted by time zone. */
export const day = (iso: string | null) =>
  iso === null
    ? "Not set"
    : new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }).format(
        new Date(`${iso}T00:00:00Z`),
      );

/** Share of `part` in `whole`, 0 to 100, for bar widths only. */
export function percent(part: string, whole: string): number {
  const base = cents(whole);
  if (base <= 0n) return 0;
  return Math.max(0, Math.min(100, Number((cents(part) * 1000n) / base) / 10));
}

export const isNegative = (value: string) => cents(value) < 0n;

/** Stored in UTC, shown in the analyst's own time zone. */
export function when(iso: string): string {
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(iso));
}

export const duration = (ms: number) => (ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);

/** 60 -> "hour", 15 -> "15 minutes": reads after "every". */
export function interval(minutes: number): string {
  if (minutes < 60) return `${minutes} minutes`;
  if (minutes === 60) return "hour";
  return minutes === 1440 ? "24 hours" : `${minutes / 60} hours`;
}

const plain = (text: string) => text.toLowerCase().replace(/[^a-z0-9$]+/g, " ").trim();

/** The sentences of `text` that have not already been said on screen. */
export function unsaid(text: string, ...said: string[]) {
  const heard = said.map(plain);
  return text
    .split(/(?<=[.!?])\s+/)
    .filter((sentence) => plain(sentence) && !heard.some((h) => h.includes(plain(sentence))))
    .join(" ");
}
