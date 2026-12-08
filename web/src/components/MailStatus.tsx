import { Mail, MailWarning, RefreshCw } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { interval, when } from "../format";
import { useStore } from "../store";

/** Whether invoices are arriving by email, and a way to look now. */
export function MailStatus({ settingsLink = true }: { settingsLink?: boolean }) {
  const { mail, send, notify } = useStore();
  const [checking, setChecking] = useState(false);
  // A server started before email intake existed sends no mail status.
  if (!mail || mail.state === "off") return null;

  const check = async () => {
    setChecking(true);
    const found = await send("/api/mail/check");
    setChecking(false);
    if (!found || (found.mail as typeof mail).error) return;
    const added = Number(found.added);
    notify(added ? `${added} ${added === 1 ? "invoice" : "invoices"} arrived by email` : "No new invoices in the inbox");
  };

  const problem = mail.state === "error";
  return (
    <div
      className={`mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-control border px-3 py-1.5 text-[13px] ${
        problem ? "border-need/40 bg-need-tint text-need" : "border-rule bg-paper text-slate"
      }`}
      role={problem ? "alert" : undefined}
    >
      {problem ? <MailWarning size={15} aria-hidden /> : <Mail size={15} aria-hidden />}
      <span className="min-w-0 flex-1 break-words">
        {mail.state === "not_connected" ? (
          <>
            Email is not connected. To connect, run <code>python tasks.py gmail</code>.
          </>
        ) : (
          <>
            {problem ? `${mail.error} ` : "Reading invoices sent to "}
            {!problem && <strong className="font-medium text-ink">{mail.address}</strong>}
            {!problem && mail.everyMinutes && ` every ${interval(mail.everyMinutes)}`}
            {mail.checkedAt && !problem && `. Last checked ${when(mail.checkedAt)}`}
            {mail.nextAt && !problem && `, next ${when(mail.nextAt)}`}
            {!problem && Boolean(mail.leftOut?.length) && (
              <span className="block text-[12px]">Left out, not invoices: {mail.leftOut!.join(", ")}</span>
            )}
          </>
        )}
      </span>
      {settingsLink && mail.state !== "not_connected" && (
        <Link to="/settings" className="text-interstate underline-offset-2 hover:underline">
          Change schedule
        </Link>
      )}
      {mail.state !== "not_connected" && (
        <button className="btn btn-sm" onClick={check} disabled={checking}>
          <RefreshCw size={13} className={checking ? "animate-spin" : ""} aria-hidden /> Check now
        </button>
      )}
    </div>
  );
}
