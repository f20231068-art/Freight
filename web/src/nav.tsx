/** Where you came from: Back goes there, and list tabs and positions are kept. */
import { ArrowLeft } from "lucide-react";
import { useEffect, useLayoutEffect, useRef } from "react";
import { Link, useLocation, useNavigate, useNavigationType, useSearchParams } from "react-router-dom";

function read<T>(key: string, empty: T): T {
  try {
    return JSON.parse(sessionStorage.getItem(key) ?? "") as T;
  } catch {
    return empty;
  }
}
const write = (key: string, value: unknown) => sessionStorage.setItem(key, JSON.stringify(value));

/** The step in this tab's history; 0 is the first page opened in it. */
const step = (): number => window.history.state?.idx ?? 0;

const NAMES: Record<string, string> = {
  "/": "Inbox",
  "/data-review": "Data review",
  "/exceptions": "Exceptions",
  "/duplicates": "Duplicates",
  "/approved": "Approved",
  "/rejected": "Rejected",
  "/invoices": "All invoices",
  "/purchase-orders": "Purchase orders",
  "/vendors": "Vendors",
  "/recycle-bin": "Recycle bin",
  "/live": "Live check",
  "/tax-rules": "Tax rules",
  "/settings": "Settings",
};

function nameOf(pathname: string, search: string) {
  const view = new URLSearchParams(search).get("view");
  if (pathname === "/rejected" && view) return view === "duplicate" ? "Rejected duplicates" : "Superseded";
  if (NAMES[pathname]) return NAMES[pathname];
  if (pathname.startsWith("/duplicates/")) return "Comparison";
  if (pathname.endsWith("/logs")) return "Logs";
  if (pathname.startsWith("/invoices/")) return "Invoice";
  if (pathname.startsWith("/vendors/")) return "Vendor";
  const po = pathname.match(/^\/purchase-orders\/([^/]+)$/)?.[1];
  return po && po !== "new" ? decodeURIComponent(po) : "Back";
}

/** The name of the page before this one, or null when this is the first. */
export const previousPage = (): string | null => (step() > 0 ? (read<string[]>("trail", [])[step() - 1] ?? "Back") : null);

/** `to` is used only when there is nothing to go back to, as in a new tab. */
export function Back({ to, label }: { to: string; label: string }) {
  const navigate = useNavigate();
  const previous = previousPage();
  const inside = (
    <>
      <ArrowLeft size={14} aria-hidden /> {previous ?? label}
    </>
  );
  return previous ? (
    <button type="button" className="btn btn-sm" aria-label={`Back to ${previous}`} onClick={() => navigate(-1)}>
      {inside}
    </button>
  ) : (
    <Link to={to} className="btn btn-sm" aria-label={`Back to ${label}`}>
      {inside}
    </Link>
  );
}

/** Notes each page visited, and puts the scroll back where it was on the way back. */
export function useTrail() {
  const { pathname, search, key } = useLocation();
  const how = useNavigationType();
  const main = useRef<HTMLElement>(null);
  const spots = useRef<number[]>([]);
  const shown = useRef(pathname);

  useLayoutEffect(() => {
    const trail = read<string[]>("trail", []);
    trail[step()] = nameOf(pathname, search);
    write("trail", trail);
    // Typing in the search box or changing a tab keeps you where you are.
    if (shown.current !== pathname && main.current) main.current.scrollTop = how === "POP" ? (spots.current[step()] ?? 0) : 0;
    shown.current = pathname;
  }, [pathname, search, key, how]);

  return {
    ref: main,
    onScroll: () => {
      spots.current[step()] = main.current?.scrollTop ?? 0;
    },
  };
}

/** The tab chosen on a list, kept in the address so Back returns to it. */
export function useView(first: string): [string, (view: string) => void] {
  const [params, setParams] = useSearchParams();
  return [
    params.get("view") ?? first,
    (view) => {
      const next = new URLSearchParams(params);
      if (view === first) next.delete("view");
      else next.set("view", view);
      setParams(next, { replace: true });
    },
  ];
}

/** A list tells the invoice page what to step through with its arrows. */
export function useRememberList(ids: string[]) {
  const joined = ids.join(",");
  useEffect(() => {
    if (joined) write("list", joined.split(","));
  }, [joined]);
}

export const rememberedList = () => read<string[]>("list", []);
