import { Banknote, Lock } from "lucide-react";
import { useRef, useState } from "react";
import { money } from "../format";
import { useStore } from "../store";
import type { Invoice } from "../types";

/** Marking as paid asks for the payment password; the server checks it. */
export function PayButton({ invoice, small }: { invoice: Invoice; small?: boolean }) {
  const { send } = useStore();
  const dialog = useRef<HTMLDialogElement>(null);
  const [password, setPassword] = useState("");
  const [wrong, setWrong] = useState(false);
  const [busy, setBusy] = useState(false);
  const name = invoice.number ?? invoice.file;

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
          <h2 className="flex items-center gap-2 text-[18px] font-bold">
            <Lock size={17} aria-hidden /> Mark as paid
          </h2>
          <p className="money mt-1 text-[13px] text-slate">
            {invoice.vendor}, {name}, {money(invoice.approvedAmount ?? invoice.amount)}
          </p>
          <label className="mt-3 block text-[13px] font-medium">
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
          <p role="alert" className="mt-1 min-h-5 text-[12px] text-stop">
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
