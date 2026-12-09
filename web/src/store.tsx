import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import type { State } from "./types";

export interface Toast {
  id: number;
  text: string;
  bad?: boolean;
}

interface Store extends State {
  loaded: boolean;
  /** Set when the server cannot be reached. */
  offline: boolean;
  setMe: (name: string) => void;
  toast: Toast | null;
  dismissToast: () => void;
  notify: (text: string, bad?: boolean) => void;
  /** Send one change to the server, then show the new state. False if it was refused. */
  send: (path: string, body?: unknown, done?: string, method?: string) => Promise<Record<string, unknown> | false>;
  /** The ids of the invoices made, or false if the upload was refused. */
  upload: (files: File[], process: boolean) => Promise<string[] | false>;
}

const EMPTY: State = { invoices: [], bin: [], groups: [], pos: [], vendors: [], users: [], me: "Priya", nextPo: "PO-1", busy: false, mail: { state: "off", address: null, checkedAt: null, error: null, leftOut: [] } };
const Context = createContext<Store | null>(null);

export function StoreProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>(EMPTY);
  const [loaded, setLoaded] = useState(false);
  const [offline, setOffline] = useState(false);
  const [me, setName] = useState(() => localStorage.getItem("user") ?? "Priya");
  const [toast, setToast] = useState<Toast | null>(null);
  const timer = useRef<number>(undefined);
  /** A reply older than the one on screen is ignored. */
  const latest = useRef(0);
  const shown = useRef(0);

  const dismissToast = useCallback(() => setToast(null), []);
  const notify = useCallback((text: string, bad = false) => {
    window.clearTimeout(timer.current);
    setToast({ id: Date.now(), text, bad });
    timer.current = window.setTimeout(() => setToast(null), bad ? 12_000 : 6_000);
  }, []);

  const refresh = useCallback(async () => {
    const turn = ++latest.current;
    try {
      const response = await fetch("/api/state", { headers: { "X-User": me }, signal: AbortSignal.timeout(30_000) });
      if (!response.ok) throw new Error(response.statusText);
      const next: State = await response.json();
      // Not "only the newest": on a slow server that would discard every reply.
      if (turn < shown.current) return;
      shown.current = turn;
      setState(next);
      setLoaded(true);
      setOffline(false);
    } catch {
      if (turn > shown.current && turn === latest.current) setOffline(true);
    }
  }, [me]);

  // Quick while something is processing, slow otherwise (other tabs and people change things too).
  // The wait starts when the reply arrives, so requests never pile up on a slow server.
  useEffect(() => {
    let wait: number | undefined;
    let stopped = false;
    const poll = async () => {
      await refresh();
      if (!stopped) wait = window.setTimeout(poll, state.busy ? 1500 : 5000);
    };
    void poll();
    return () => {
      stopped = true;
      window.clearTimeout(wait);
    };
  }, [refresh, state.busy]);

  const request = useCallback(
    async (path: string, init: RequestInit, done?: string) => {
      try {
        const response = await fetch(path, { ...init, headers: { ...init.headers, "X-User": me } });
        const body = await response.json().catch(() => ({}));
        if (!response.ok) {
          notify(typeof body.detail === "string" ? body.detail : "That did not work. Try again.", true);
          await refresh();
          return false;
        }
        await refresh();
        if (done) notify(done);
        return body as Record<string, unknown>;
      } catch {
        notify("The server cannot be reached.", true);
        return false;
      }
    },
    [me, notify, refresh],
  );

  const send = useCallback<Store["send"]>(
    (path, body, done, method = "POST") =>
      request(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) }, done),
    [request],
  );

  const upload = useCallback(
    async (files: File[], process: boolean) => {
      const form = new FormData();
      files.forEach((file) => form.append("files", file));
      const count = `${files.length} ${files.length === 1 ? "invoice" : "invoices"}`;
      const body = await request(
        `/api/uploads?process=${process}`,
        { method: "POST", body: form },
        process ? `${count} uploaded and being checked` : `${count} added to the Inbox`,
      );
      return body ? ((body.ids as string[] | undefined) ?? []) : false;
    },
    [request],
  );

  const setMe = useCallback((name: string) => {
    localStorage.setItem("user", name);
    setName(name);
  }, []);

  const value = useMemo(
    () => ({ ...state, me, loaded, offline, setMe, toast, dismissToast, notify, send, upload }),
    [state, me, loaded, offline, setMe, toast, dismissToast, notify, send, upload],
  );
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useStore(): Store {
  const store = useContext(Context);
  if (!store) throw new Error("StoreProvider is missing");
  return store;
}
