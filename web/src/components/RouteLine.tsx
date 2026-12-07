import { Check, Flag } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { duration } from "../format";
import type { Stage } from "../types";

const WORD = { done: "Done", flagged: "Stopped here", running: "Running", waiting: "Not run" };

function Stop({ state }: { state: Stage["state"] }) {
  if (state === "done")
    return (
      <motion.span
        initial={{ scale: 0.5 }}
        animate={{ scale: 1 }}
        className="grid size-4 place-items-center rounded-full bg-ink text-white"
      >
        <Check size={10} strokeWidth={3} aria-hidden />
      </motion.span>
    );
  if (state === "flagged")
    return (
      <span className="grid size-5 place-items-center rounded-full bg-need text-white ring-4 ring-need-tint">
        <Flag size={11} strokeWidth={2.5} aria-hidden />
      </span>
    );
  if (state === "running")
    return <span className="size-4 animate-[route-pulse_1s_ease-out_infinite] rounded-full border-4 border-interstate bg-paper" />;
  return <span className="size-3 rounded-full border-2 border-edge bg-paper" />;
}

/** The pipeline drawn as stops on a shipment route. */
export function RouteLine({ stages }: { stages: Stage[] }) {
  const [open, setOpen] = useState<number | null>(null);
  const flagged = stages.findIndex((s) => s.state === "flagged");

  return (
    <ol aria-label="Processing route">
      {stages.map((stage, index) => {
        const expanded = open === index || (open === null && index === flagged);
        const travelled = stage.state === "done" && stages[index + 1]?.state !== "waiting";
        return (
          <li key={stage.name} className="relative flex gap-2.5">
            {index < stages.length - 1 && (
              <span
                aria-hidden
                className={`absolute bottom-[-8px] left-[9px] top-6 border-l-2 transition-colors duration-300 ${
                  travelled ? "border-solid border-ink" : "border-dashed border-edge"
                }`}
              />
            )}
            <span className="relative flex h-8 w-5 shrink-0 items-center justify-center">
              <Stop state={stage.state} />
            </span>
            <div className="min-w-0 flex-1">
              <button
                onClick={() => setOpen(expanded ? -1 : index)}
                aria-expanded={expanded}
                className={`flex min-h-8 w-full items-center justify-between gap-2 rounded-control px-1.5 text-left text-[13px] transition-colors hover:bg-dock pointer-coarse:min-h-11 ${
                  stage.state === "waiting" ? "text-slate" : ""
                } ${stage.state === "flagged" || stage.state === "running" ? "font-semibold" : ""}`}
              >
                <span>{stage.name}</span>
                <span className="money shrink-0 whitespace-nowrap text-[11px] font-normal text-slate">
                  {stage.ms !== null && stage.state === "done" ? duration(stage.ms) : ""}
                  <span className="sr-only"> {WORD[stage.state]}</span>
                </span>
              </button>
              <AnimatePresence initial={false}>
                {expanded && (
                  <motion.div
                    initial={{ height: 0, opacity: 0 }}
                    animate={{ height: "auto", opacity: 1 }}
                    exit={{ height: 0, opacity: 0 }}
                    className="overflow-hidden"
                  >
                    <p className={`mb-1 px-1.5 text-[12px] ${stage.state === "flagged" ? "text-need" : "text-slate"}`}>
                      {stage.found ?? WORD[stage.state]}
                    </p>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
