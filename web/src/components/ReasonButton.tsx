import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { typing } from "./Shell";

/** One button plus a reason picker, never a form (UX U5). */
export function ReasonButton({
  label,
  reasons,
  primary,
  shortcut,
  onChoose,
}: {
  label: string;
  reasons: string[];
  primary?: boolean;
  shortcut?: string;
  onChoose: (reason: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!shortcut) return;
    const onKey = (e: KeyboardEvent) => {
      if (typing(e.target) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key.toLowerCase() === shortcut) setOpen(true);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [shortcut]);

  useEffect(() => {
    if (!open) return;
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !root.current?.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener("keydown", close);
    window.addEventListener("pointerdown", close);
    root.current?.querySelector<HTMLButtonElement>("[data-reason]")?.focus();
    return () => {
      window.removeEventListener("keydown", close);
      window.removeEventListener("pointerdown", close);
    };
  }, [open]);

  return (
    <div ref={root} className="relative">
      <button
        className={`btn ${primary ? "btn-primary" : ""}`}
        aria-expanded={open}
        aria-keyshortcuts={shortcut}
        title={shortcut && `Key: ${shortcut.toUpperCase()}`}
        onClick={() => setOpen(!open)}
      >
        {label}
      </button>
      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0, y: -4, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -4 }}
            className="absolute left-0 top-full z-20 mt-1.5 w-60 origin-top-left rounded-panel bg-paper p-1.5 shadow-float"
          >
            <p className="px-2 py-1 text-[12px] text-slate">Why?</p>
            {reasons.map((reason) => (
              <button
                key={reason}
                data-reason
                className="block w-full rounded-control px-2 py-1.5 text-left text-[13px] hover:bg-dock pointer-coarse:py-3"
                onClick={() => {
                  setOpen(false);
                  onChoose(reason);
                }}
              >
                {reason}
              </button>
            ))}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
