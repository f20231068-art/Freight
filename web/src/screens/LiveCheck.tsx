import { Check, CircleDashed, ExternalLink, FileText, Flag, LoaderCircle, Upload, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { StatusPill } from "../components/StatusPill";
import { duration, money } from "../format";
import { useStore } from "../store";
import type { Status } from "../types";

interface Step {
  name: string;
  state: "done" | "flagged" | "running" | "waiting";
  found: string | null;
  ms: number | null;
}

interface Log {
  id: string;
  file: string;
  number: string | null;
  status: Status;
  amount: string | null;
  headline: string;
  why: string;
  steps: Step[];
}

const MARK = {
  done: { Icon: Check, tone: "bg-ink text-white", word: "Passed" },
  flagged: { Icon: Flag, tone: "bg-need text-white", word: "Flagged" },
  running: { Icon: LoaderCircle, tone: "bg-interstate text-white", word: "Running" },
  waiting: { Icon: CircleDashed, tone: "border border-edge bg-paper text-slate", word: "Not run" },
};

const KEY = "live-check-ids";
const MAX_BYTES = 20 * 1024 * 1024;
const remembered = (): string[] => {
  try {
    return JSON.parse(sessionStorage.getItem(KEY) ?? "[]") as string[];
  } catch {
    return [];
  }
};

/** Done once the invoice has left the queue and no step is still running. */
const finished = (log: Log) => log.status !== "processing" && log.status !== "ready" && !log.steps.some((s) => s.state === "running");

function Run({ log }: { log: Log }) {
  const done = finished(log);
  const active = log.steps.findIndex((s) => s.state === "running");
  const passed = log.steps.filter((s) => s.state === "done" || s.state === "flagged").length;
  return (
    <section className="panel overflow-hidden" aria-label={log.file}>
      <header className="flex flex-wrap items-center gap-3 border-b border-rule px-4 py-3">
        <FileText size={18} strokeWidth={1.75} className="shrink-0 text-slate" aria-hidden />
        <div className="min-w-0 flex-1">
          <p className="truncate font-semibold">{log.number ?? log.file}</p>
          {log.number && <p className="truncate text-meta text-slate">{log.file}</p>}
        </div>
        {log.amount && <span className="money">{money(log.amount)}</span>}
        {done ? (
          <StatusPill status={log.status} />
        ) : (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-idle-tint px-2.5 py-0.5 text-meta font-medium text-idle">
            <LoaderCircle size={13} className="animate-spin" aria-hidden /> Checking
          </span>
        )}
        <Link to={`/invoices/${log.id}`} className="btn btn-sm">
          Open <ExternalLink size={13} aria-hidden />
        </Link>
      </header>

      <div className="h-1 bg-dock" role="progressbar" aria-valuemin={0} aria-valuemax={log.steps.length} aria-valuenow={passed}>
        <div className="h-full bg-interstate transition-[width] duration-300" style={{ width: `${(passed / log.steps.length) * 100}%` }} />
      </div>

      <ol className="divide-y divide-rule">
        {log.steps.map((step, index) => {
          const { tone, word } = MARK[step.state];
          // Before the first step starts, show the first one as the one being waited on.
          const now = !done && (index === active || (active === -1 && index === passed));
          const Mark = now ? MARK.running.Icon : MARK[step.state].Icon;
          return (
            <li key={step.name} className={`flex items-center gap-3 px-4 py-2 ${now ? "bg-interstate-tint" : ""} ${step.state === "waiting" && !now ? "text-slate" : ""}`}>
              <span className={`grid size-5 shrink-0 place-items-center rounded-full ${now ? MARK.running.tone : tone}`}>
                <Mark size={12} strokeWidth={2.5} className={now ? "animate-spin" : ""} aria-hidden />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block font-medium">
                  {index + 1}. {step.name} <span className="sr-only">{now ? "Running" : word}</span>
                </span>
                <span className={`block truncate text-meta ${step.state === "flagged" ? "text-need" : "text-slate"}`}>
                  {step.found ?? (now ? "Working on it" : done ? "Not run" : "Waiting")}
                </span>
              </span>
              <span className="money shrink-0 text-meta text-slate">{step.ms ? duration(step.ms) : ""}</span>
            </li>
          );
        })}
      </ol>

      {done && (
        <footer className="border-t border-rule px-4 py-3">
          <p className="font-semibold">{log.headline}</p>
          {log.why && <p className="mt-0.5 text-body text-slate">{log.why}</p>}
        </footer>
      )}
    </section>
  );
}

/** Drop a PDF and watch each of its checks run. What is dropped here also lands in the Inbox. */
export function LiveCheck() {
  const { upload, notify } = useStore();
  const input = useRef<HTMLInputElement>(null);
  const [ids, setIds] = useState<string[]>(remembered);
  const [logs, setLogs] = useState<Record<string, Log>>({});
  const [over, setOver] = useState(false);
  const [sending, setSending] = useState(false);

  const load = useCallback(async (list: string[]) => {
    const got = await Promise.all(
      list.map(async (id) => {
        try {
          const response = await fetch(`/api/invoices/${id}/logs`);
          return response.ok ? ((await response.json()) as Log) : null;
        } catch {
          return null;
        }
      }),
    );
    setLogs((old) => {
      const next = { ...old };
      got.forEach((log) => log && (next[log.id] = log));
      return next;
    });
  }, []);

  useEffect(() => {
    sessionStorage.setItem(KEY, JSON.stringify(ids));
  }, [ids]);

  // Quick while anything is still being checked; the wait starts when the reply arrives.
  const waiting = ids.filter((id) => !logs[id] || !finished(logs[id]));
  const pending = waiting.join(",");
  useEffect(() => {
    let stopped = false;
    let timer: number | undefined;
    const tick = async () => {
      await load(pending ? pending.split(",") : []);
      if (!stopped && pending) timer = window.setTimeout(tick, 700);
    };
    if (pending) void tick();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [pending, load]);

  // Show earlier runs once, when the page opens.
  useEffect(() => {
    if (ids.length) void load(ids);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const add = async (list: FileList | File[] | null) => {
    const files = [...(list ?? [])];
    if (!files.length || sending) return;
    const good: File[] = [];
    for (const file of files) {
      const head = new TextDecoder().decode(await file.slice(0, 5).arrayBuffer());
      if (file.size === 0 || file.size > MAX_BYTES || head !== "%PDF-") notify(`${file.name} was left out: it is not a PDF under 20 MB.`, true);
      else good.push(file);
    }
    if (!good.length) return;
    setSending(true);
    const made = await upload(good, true);
    setSending(false);
    if (made) {
      setIds((old) => [...made.slice().reverse(), ...old]);
      void load(made);
    }
  };

  const clear = () => {
    setIds([]);
    setLogs({});
  };

  return (
    <div className="mx-auto max-w-4xl px-3 py-4 sm:px-5">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-page font-bold">Live check</h1>
        {ids.length > 0 && (
          <button className="btn btn-sm ml-auto" onClick={clear}>
            <X size={13} aria-hidden /> Clear this list
          </button>
        )}
      </div>
      <p className="mt-1 text-body text-slate">Drop a PDF and watch each check run. Every file is also added to the Inbox.</p>

      <button
        type="button"
        onClick={() => input.current?.click()}
        onDragEnter={() => setOver(true)}
        onDragLeave={() => setOver(false)}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          e.stopPropagation(); // the page-wide drop would open the upload panel too
          setOver(false);
          void add(e.dataTransfer.files);
        }}
        className={`mt-4 flex w-full flex-col items-center gap-2 rounded-panel border border-dashed px-6 py-8 text-center transition-colors ${
          over ? "border-interstate bg-interstate-tint" : "border-edge bg-paper hover:bg-dock"
        }`}
      >
        {sending ? <LoaderCircle size={22} className="animate-spin text-interstate" aria-hidden /> : <Upload size={22} strokeWidth={1.75} className="text-interstate" aria-hidden />}
        <span className="font-medium">{sending ? "Uploading" : "Drop PDF invoices here"}</span>
        <span className="text-body text-slate">or choose files, up to 20 MB each</span>
      </button>
      <input
        ref={input}
        type="file"
        accept="application/pdf,.pdf"
        multiple
        hidden
        onChange={(e) => {
          const picked = [...(e.target.files ?? [])]; // copy first: resetting the input empties the list
          e.target.value = "";
          void add(picked);
        }}
      />

      <div className="mt-4 space-y-4" aria-live="polite">
        {ids.map((id) =>
          logs[id] ? (
            <Run key={id} log={logs[id]} />
          ) : (
            <p key={id} className="flex items-center gap-2 text-body text-slate">
              <LoaderCircle size={15} className="animate-spin" aria-hidden /> Starting
            </p>
          ),
        )}
        {ids.length === 0 && <p className="py-6 text-center text-body text-slate">Nothing checked yet in this session.</p>}
      </div>
    </div>
  );
}
