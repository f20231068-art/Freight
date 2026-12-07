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

export function sumMoney(values: (string | null)[]): string {
  const total = values.reduce((sum, v) => (v === null ? sum : sum + cents(v)), 0n);
  const size = total < 0n ? -total : total;
  return `${total < 0n ? "-" : ""}${size / 100n}.${String(size % 100n).padStart(2, "0")}`;
}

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
