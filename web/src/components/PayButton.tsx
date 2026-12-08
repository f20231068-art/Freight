import { Banknote, Lock } from "lucide-react";
import { useRef, useState } from "react";
import { money } from "../format";
import { useStore } from "../store";
import type { Invoice } from "../types";

/** Only the AP lead marks as paid, with the payment password; the server checks both. */
export function PayButton({ invoice, small }: { invoice: Invoice; small?: boolean }) {
  const { send, users, me } = useStore();
  const lead = users.some((u) => u.name === me && u.role === "lead");
  const dialog = useRef<HTMLDialogElement>(null);
  const [password, setPassword] = useState("");
  const [wrong, setWrong] = useState(false);
  const [busy, setBusy] = useState(false);
  const name = invoice.number ?? invoice.file;

  // An analyst gets no button at all. In a table row, the status beside it is enough.
  if (!lead)
    return small ? null : (
      <p className="flex w-full items-center gap-2 text-body text-slate">
        <Lock size={15} aria-hidden /> Only the AP lead can mark this as paid.
      </p>
    );

  return (
    <>
      <button
        className={`btn ${small ? "btn-sm" : "btn-primary"}`}
        onClick={() => {
          setPassword("");
          setWrong(false);
          dialog.current?.showModal();
        }}
      >
        {!small && <Banknote size={15} aria-hidden />}
        {small ? "Mark paid" : "Mark as paid"}
      </button>
      <dialog
        ref={dialog}
        aria-label={`Mark ${name} as paid`}
        // Inside a clickable row: keep clicks here from opening the invoice.
        onClick={(e) => {
          e.stopPropagation();
          if (e.target === dialog.current) dialog.current?.close();
        }}
        className="m-auto w-[min(420px,calc(100vw-24px))] rounded-panel bg-paper p-0 text-left text-ink shadow-float backdrop:bg-ink/40 open:animate-[slide-up_220ms_ease-out]"
      >
        <form
          className="p-5"
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            const done = await send(`/api/invoices/${invoice.id}/paid`, { password }, `${name} marked as paid`);
            setBusy(false);
            if (done) dialog.current?.close();
            else setWrong(true);
          }}
        >
          <h2 className="flex items-center gap-2 text-title font-bold">
            <Lock size={17} aria-hidden /> Mark as paid
          </h2>
          <p className="money mt-1 text-body text-slate">
            {invoice.vendor}, {name}, {money(invoice.approvedAmount ?? invoice.amount)}
          </p>
          <label className="mt-3 block text-body font-medium">
            Payment password
            <input
              type="password"
              autoFocus
              required
              autoComplete="off"
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
                setWrong(false);
              }}
              aria-invalid={wrong}
              className={`input mt-1 w-full ${wrong ? "border-stop" : ""}`}
            />
          </label>
          <p role="alert" className="mt-1 min-h-5 text-meta text-stop">
            {wrong ? "Not marked as paid. Check the password." : ""}
          </p>
          <div className="mt-2 flex justify-end gap-2">
            <button type="button" className="btn" onClick={() => dialog.current?.close()}>
              Cancel
            </button>
            <button className="btn btn-primary" disabled={busy || !password}>
              Mark as paid
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}
