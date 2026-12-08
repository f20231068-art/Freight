import {
  ChartColumn,
  Check,
  CircleAlert,
  CircleCheck,
  CircleX,
  TriangleAlert,
  WifiOff,
  Copy,
  Files,
  Inbox,
  LoaderCircle,
  Menu,
  Percent,
  ScanSearch,
  ScrollText,
  Search,
  Settings,
  Upload,
  Wallet,
  X,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useTrail } from "../nav";
import { useStore } from "../store";
import type { Status } from "../types";
import { FilterMenu } from "./FilterMenu";
import { UploadPanel } from "./UploadPanel";

type Item = { to: string; label: string; Icon: typeof Inbox; count?: Status; later?: boolean };

const NAV: { group: string; items: Item[] }[] = [
  {
    group: "Work",
    items: [
      { to: "/", label: "Inbox", Icon: Inbox, count: "ready" },
      { to: "/data-review", label: "Data review", Icon: ScanSearch, count: "review" },
      { to: "/exceptions", label: "Exceptions", Icon: CircleAlert, count: "exception" },
      { to: "/duplicates", label: "Duplicates", Icon: Copy, count: "held" },
    ],
  },
  {
    group: "Records",
    items: [
      { to: "/approved", label: "Approved", Icon: CircleCheck },
      { to: "/rejected", label: "Rejected", Icon: CircleX },
      { to: "/invoices", label: "All invoices", Icon: Files },
      { to: "/purchase-orders", label: "Purchase orders", Icon: Wallet },
    ],
  },
  {
    group: "Insight",
    items: [
      { to: "/overview", label: "Overview", Icon: ChartColumn, later: true },
      { to: "/rules", label: "Rules and audit", Icon: ScrollText, later: true },
    ],
  },
  {
    group: "",
    items: [
      { to: "/tax-rules", label: "Tax rules", Icon: Percent },
      { to: "/settings", label: "Settings", Icon: Settings },
    ],
  },
];

const LISTS = ["/", "/data-review", "/exceptions", "/duplicates", "/approved", "/rejected", "/invoices", "/purchase-orders"];

export const typing = (target: EventTarget | null) =>
  target instanceof HTMLElement && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName));

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { invoices, groups } = useStore();
  const openGroups = groups.filter((g) => !g.decision).length;
  return (
    <nav aria-label="Main" className="flex h-full flex-col gap-5 overflow-y-auto px-3 py-4">
      <div className="flex items-center gap-2.5 px-2">
        <span className="grid size-8 place-items-center rounded-control bg-ink">
          <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden>
            <path d="M8 4v16M8 7h8M8 13h5" stroke="white" strokeWidth="2" fill="none" strokeLinecap="round" />
            <circle cx="17.5" cy="7" r="2.2" fill="white" />
          </svg>
        </span>
        <span className="font-display text-section font-bold leading-tight">Freight AP</span>
      </div>
      {NAV.map(({ group, items }) => (
        <div key={group} className={group ? "" : "mt-auto border-t border-rule pt-3"}>
          {group && <p className="mb-1 px-2 text-meta text-slate">{group}</p>}
          <ul>
            {items.map(({ to, label, Icon, count, later }) => {
              const waiting =
                count === "held" ? openGroups : count ? invoices.filter((i) => i.status === count).length : 0;
              return (
                <li key={to}>
                  <NavLink
                    to={to}
                    end={to === "/" || to === "/invoices"}
                    onClick={onNavigate}
                    className={({ isActive }) =>
                      `group flex h-9 items-center gap-2.5 rounded-control px-2 text-body transition-colors pointer-coarse:h-11 ${
                        isActive ? "bg-interstate-tint font-semibold text-interstate" : later ? "text-slate hover:bg-dock" : "hover:bg-dock"
                      }`
                    }
                  >
                    <Icon size={18} strokeWidth={1.75} aria-hidden />
                    <span className="flex-1">{label}</span>
                    {later && <span className="text-meta text-slate">Later</span>}
                    {waiting > 0 && (
                      <span className="money min-w-5 rounded-full bg-idle-tint px-1.5 text-center text-meta font-medium text-idle">
                        {waiting}
                      </span>
                    )}
                  </NavLink>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}

export function Shell() {
  const { invoices, toast, dismissToast, offline, me, users, setMe } = useStore();
  const [uploading, setUploading] = useState<File[] | null>(null);
  const [menu, setMenu] = useState(false);
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const running = invoices.filter((i) => i.status === "processing").length;
  const query = params.get("q") ?? "";

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMenu(false);
      if (typing(event.target) || event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key.toLowerCase() === "u") setUploading([]);
      if (event.key === "/") {
        event.preventDefault();
        document.getElementById("search")?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Dropping PDFs anywhere opens the upload panel with them.
  useEffect(() => {
    const over = (e: DragEvent) => e.dataTransfer?.types.includes("Files") && e.preventDefault();
    const drop = (e: DragEvent) => {
      if (!e.dataTransfer?.files.length) return;
      e.preventDefault();
      setUploading((current) => current ?? [...e.dataTransfer!.files]);
    };
    window.addEventListener("dragover", over);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragover", over);
      window.removeEventListener("drop", drop);
    };
  }, []);

  const trail = useTrail();

  const search = (value: string) => {
    // On a list, search it. From a single record, open the matching list and keep a way back.
    const list = LISTS.includes(pathname) ? pathname : pathname.startsWith("/purchase-orders") ? "/purchase-orders" : "/invoices";
    const next = new URLSearchParams(list === pathname ? params : undefined);
    if (value) next.set("q", value);
    else next.delete("q");
    navigate({ pathname: list, search: next.toString() }, { replace: list === pathname });
  };

  return (
    <div className="grid h-dvh grid-cols-1 lg:grid-cols-[224px_minmax(0,1fr)]">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-paper focus:p-2">
        Skip to content
      </a>
      <aside className="hidden min-h-0 border-r border-rule bg-paper lg:block">
        <Sidebar />
      </aside>

      <AnimatePresence>
        {menu && (
          <motion.div className="fixed inset-0 z-40 lg:hidden" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
            <button className="absolute inset-0 bg-ink/30" aria-label="Close menu" onClick={() => setMenu(false)} />
            <motion.aside
              className="absolute inset-y-0 left-0 w-64 bg-paper shadow-float"
              initial={{ x: -32 }}
              animate={{ x: 0 }}
              exit={{ x: -32 }}
            >
              <Sidebar onNavigate={() => setMenu(false)} />
            </motion.aside>
          </motion.div>
        )}
      </AnimatePresence>

      <div className="flex min-h-0 min-w-0 flex-col">
        <header className="flex h-14 shrink-0 items-center gap-1.5 sm:gap-3 border-b border-rule bg-paper px-3 sm:px-5">
          <button className="btn size-9 px-0 lg:hidden pointer-coarse:size-11" aria-label="Open menu" onClick={() => setMenu(true)}>
            <Menu size={18} aria-hidden />
          </button>
          <label className="relative min-w-0 max-w-md flex-1">
            <span className="sr-only">Search invoices</span>
            <Search size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate" aria-hidden />
            <input
              id="search"
              value={query}
              onChange={(e) => search(e.target.value)}
              placeholder="Search"
              className="h-9 w-full rounded-control border border-rule bg-dock pl-9 pr-8 text-body outline-offset-0 transition-colors placeholder:text-slate focus:bg-paper pointer-coarse:h-11"
            />
            <kbd className="absolute right-2.5 top-1/2 hidden -translate-y-1/2 rounded border border-edge bg-paper px-1.5 text-micro text-slate sm:block">/</kbd>
          </label>
          <div className="ml-auto flex items-center gap-1.5 sm:gap-3">
            <p className="hidden items-center gap-1.5 text-body text-slate md:flex" aria-live="polite">
              {running > 0 && (
                <>
                  <LoaderCircle size={15} className="animate-spin" aria-hidden />
                  Processing {running} now
                </>
              )}
            </p>
            <FilterMenu />
            <button className="btn btn-primary max-sm:px-2" onClick={() => setUploading([])}>
              <Upload size={16} aria-hidden />
              <span className="max-sm:sr-only">Upload invoices</span>
            </button>
            <label className="flex items-center">
              <span className="sr-only">Working as</span>
              <select className="input w-36 max-sm:w-22" value={me} onChange={(e) => setMe(e.target.value)} title="Working as">
                {users.map((u) => (
                  <option key={u.name} value={u.name}>
                    {u.name}, {u.role}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </header>
        {offline && (
          <p role="alert" className="flex items-center gap-2 bg-stop-tint px-5 py-2 text-body text-stop">
            <WifiOff size={15} aria-hidden /> The server cannot be reached. What you see may be out of date.
          </p>
        )}
        <main id="main" {...trail} className="min-h-0 flex-1 overflow-y-auto">
          <Outlet />
        </main>
      </div>

      <UploadPanel files={uploading} onClose={() => setUploading(null)} />

      <div className="pointer-events-none fixed inset-x-0 bottom-5 z-50 flex justify-center px-4" aria-live="polite">
        <AnimatePresence mode="wait">
          {toast && (
            <motion.div
              key={toast.id}
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: 6 }}
              className="pointer-events-auto flex items-center gap-3 rounded-panel bg-ink py-2 pl-4 pr-2 text-body text-white shadow-float"
            >
              {toast.bad ? <TriangleAlert size={16} className="shrink-0 text-[#ffb4ad]" aria-hidden /> : <Check size={16} className="shrink-0" aria-hidden />}
              <span>{toast.text}</span>
              <button className="rounded-control p-1.5 hover:bg-white/10" aria-label="Dismiss" onClick={dismissToast}>
                <X size={14} aria-hidden />
              </button>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}
