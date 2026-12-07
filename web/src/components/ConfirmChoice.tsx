import { Check, UserCheck, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Action, GroupOption } from "../types";

export const CHOICE: Record<Action, { title: string; confirm: string; reasons: string[] }> = {
  keep_newer: {
    title: "Keep the newer invoice?",
    confirm: "Keep the newer one",
    reasons: ["Vendor confirmed the revision", "Newer one is the complete bill"],
  },
  keep_older: {
    title: "Keep the earlier invoice?",
    confirm: "Keep the earlier one",
    reasons: ["Identical resend", "Newer copy is wrong"],
  },
  pay_difference: {
    title: "Pay only the difference?",
    confirm: "Pay the difference",
    reasons: ["Added charge is correct", "Vendor confirmed the extra charge"],
  },
  keep_both: {
    title: "Keep both invoices?",
    confirm: "Keep both",
    reasons: ["Separate shipments", "Separate charges for one shipment"],
  },
  discard_all: {
    title: "Reject both and ask for one clean invoice?",
    confirm: "Reject both",
    reasons: ["Vendor sent conflicting versions", "Neither copy is correct"],
  },
};

/** When the earlier invoice is already paid, keeping it is really removing the new copy. */
const REMOVE_NEW = { title: "Remove the new copy?", confirm: "Remove the new copy" };

/** Shows what will happen and takes the reason before anything changes. */
export function ConfirmChoice({
  option,
  olderPaid,
  onClose,
  onConfirm,
}: {
  option: GroupOption | null;
  olderPaid: boolean;
  onClose: () => void;
  onConfirm: (reason: string, note: string) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");

  useEffect(() => {
    if (option) {
      setReason("");
      setNote("");
      if (!dialog.current?.open) dialog.current?.showModal();
    } else dialog.current?.close();
  }, [option]);

  const text = option && { ...CHOICE[option.action], ...(olderPaid && option.action === "keep_older" && REMOVE_NEW) };
  const needsSecond = Boolean(option?.secondApprover.length);

  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      onClick={(e) => e.target === dialog.current && onClose()}
      aria-labelledby="confirm-title"
      className="m-auto w-[min(480px,calc(100vw-24px))] rounded-panel bg-paper p-0 text-ink shadow-float backdrop:bg-ink/40 open:animate-[slide-up_220ms_ease-out]"
    >
      {option && text && (
        <form
          method="dialog"
          onSubmit={(e) => {
            e.preventDefault();
            if (reason) onConfirm(reason, note.trim());
          }}
        >
          <div className="flex items-start justify-between gap-3 px-5 pt-4">
            <h2 id="confirm-title" className="text-[20px] font-bold leading-snug">
              {text.title}
            </h2>
            <button type="button" className="btn btn-sm px-2" aria-label="Close" onClick={onClose}>
              <X size={15} aria-hidden />
            </button>
          </div>
          <div className="space-y-4 px-5 py-4">
            <ul className="space-y-1.5">
              {option.effects.map((effect) => (
                <li key={effect} className="flex gap-2">
                  <Check size={16} className="mt-0.5 shrink-0 text-slate" aria-hidden />
                  {effect}
                </li>
              ))}
            </ul>
            {needsSecond && (
              <p className="flex gap-2 rounded-control bg-need-tint p-3 text-[13px] text-need">
                <UserCheck size={16} className="mt-0.5 shrink-0" aria-hidden />
                <span>
                  A second person has to approve this. {option.secondApprover.join(". ")}. Nothing changes until they
                  do.
                </span>
              </p>
            )}
            <fieldset>
              <legend className="mb-1.5 text-[13px] font-semibold">Why?</legend>
              <div className="flex flex-wrap gap-2">
                {text.reasons.map((r) => (
                  <label
                    key={r}
                    className={`cursor-pointer rounded-full border px-3 py-1.5 text-[13px] transition-colors has-focus-visible:outline-2 has-focus-visible:outline-interstate pointer-coarse:py-3 ${
                      reason === r ? "border-interstate bg-interstate-tint font-medium" : "border-edge hover:bg-dock"
                    }`}
                  >
                    <input type="radio" name="reason" value={r} checked={reason === r} onChange={() => setReason(r)} className="sr-only" />
                    {r}
                  </label>
                ))}
              </div>
            </fieldset>
            <label className="block">
              <span className="mb-1 block text-[13px] font-semibold">
                Note <span className="font-normal text-slate">(optional)</span>
              </span>
              <textarea
                value={note}
                onChange={(e) => setNote(e.target.value)}
                rows={2}
                className="w-full rounded-control border border-edge px-3 py-2 text-[13px]"
              />
            </label>
          </div>
          <div className="flex items-center justify-end gap-2 border-t border-rule px-5 py-3">
            {!reason && <span className="mr-auto text-[12px] text-slate">Pick a reason to continue</span>}
            <button type="button" className="btn" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={!reason}>
              {needsSecond ? "Send for approval" : text.confirm}
            </button>
          </div>
        </form>
      )}
    </dialog>
  );
}
