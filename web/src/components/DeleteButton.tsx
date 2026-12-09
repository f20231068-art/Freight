import { Trash2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useStore } from "../store";
import type { Invoice } from "../types";

export const DELETE_REASONS = ["Entered by mistake", "Duplicate upload", "Not a freight invoice", "Test file", "Other"];

/** Moves an invoice to the recycle bin, after the person has read what changes and given a reason. */
export function DeleteButton({ invoice }: { invoice: Invoice }) {
  const { send } = useStore();
  const navigate = useNavigate();
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const name = invoice.number ?? invoice.file;

  useEffect(() => {
    if (open) {
      setReason("");
      setNote("");
      if (!dialog.current?.open) dialog.current?.showModal();
    } else dialog.current?.close();
  }, [open]);

  const confirm = async () => {
    const done = await send(`/api/invoices/${invoice.id}/delete`, { reason, note }, `${name} moved to the recycle bin`);
    if (done) {
      setOpen(false);
      navigate("/recycle-bin");
    }
  };

  return (
    <>
      <button className="btn" onClick={() => setOpen(true)}>
        <Trash2 size={15} aria-hidden /> Delete
      </button>
      <dialog
        ref={dialog}
        onClose={() => setOpen(false)}
        onClick={(e) => e.target === dialog.current && setOpen(false)}
        aria-labelledby="delete-title"
        className="m-auto w-[min(480px,calc(100vw-24px))] rounded-panel bg-paper p-0 text-ink shadow-float backdrop:bg-ink/40 open:animate-[slide-up_220ms_ease-out]"
      >
        {open && (
          <form
            method="dialog"
            onSubmit={(e) => {
              e.preventDefault();
              if (reason && (reason !== "Other" || note.trim())) void confirm();
            }}
          >
            <div className="flex items-start justify-between gap-3 px-5 pt-4">
              <h2 id="delete-title" className="text-title font-bold leading-snug">
                Delete {name}?
              </h2>
              <button type="button" className="btn btn-sm px-2" aria-label="Close" onClick={() => setOpen(false)}>
                <X size={15} aria-hidden />
              </button>
            </div>
            <div className="space-y-4 px-5 py-4">
              <ul className="list-disc space-y-1.5 pl-5">
                <li>It moves to the recycle bin and leaves every list, PO and vendor total.</li>
                <li>Later invoices are never checked against it, so it cannot cause a duplicate hold.</li>
                {invoice.po && <li>Anything it holds or has billed on {invoice.po} goes back to the PO.</li>}
                {invoice.group && <li>If it is half of a duplicate pair, the other invoice is checked again on its own.</li>}
                <li>You can restore it from the recycle bin; it is then checked again from the start.</li>
              </ul>
              <fieldset>
                <legend className="mb-1.5 text-body font-semibold">Why?</legend>
                <div className="flex flex-wrap gap-2">
                  {DELETE_REASONS.map((r) => (
                    <label
                      key={r}
                      className={`cursor-pointer rounded-full border px-3 py-1.5 text-body transition-colors has-focus-visible:outline-2 has-focus-visible:outline-interstate pointer-coarse:py-3 ${
                        reason === r ? "border-interstate bg-interstate-tint font-medium" : "border-edge hover:bg-dock"
                      }`}
                    >
                      <input type="radio" name="delete-reason" value={r} checked={reason === r} onChange={() => setReason(r)} className="sr-only" />
                      {r}
                    </label>
                  ))}
                </div>
              </fieldset>
              <label className="block">
                <span className="mb-1 block text-body font-semibold">
                  Note <span className="font-normal text-slate">{reason === "Other" ? "(say what the reason is)" : "(optional)"}</span>
                </span>
                <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} className="w-full rounded-control border border-edge px-3 py-2 text-body" />
              </label>
            </div>
            <div className="flex items-center justify-end gap-2 border-t border-rule px-5 py-3">
              {!reason && <span className="mr-auto text-meta text-slate">Pick a reason to continue</span>}
              <button type="button" className="btn" onClick={() => setOpen(false)}>
                Cancel
              </button>
              <button type="submit" className="btn bg-stop text-paper hover:bg-stop/90 disabled:opacity-50" disabled={!reason || (reason === "Other" && !note.trim())}>
                Move to recycle bin
              </button>
            </div>
          </form>
        )}
      </dialog>
    </>
  );
}
