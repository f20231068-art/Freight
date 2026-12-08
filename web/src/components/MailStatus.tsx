import { Mail, MailWarning, RefreshCw } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { interval, when } from "../format";
import { useStore } from "../store";

/** Today needs only the time. */
const short = (iso: string) => (new Date(iso).toDateString() === new Date().toDateString() ? when(iso).split(", ")[1] : when(iso));

/** Whether invoices are arriving by email, and a way to look now. Sits beside a page title. */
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

  if (mail.state === "not_connected")
    return (
      <p className="flex items-center gap-2 text-body text-slate">
        <Mail size={16} aria-hidden /> Email is not connected. Run <code>python tasks.py gmail</code>.
      </p>
    );

  const problem = mail.state === "error";
  return (
    <div className={`flex min-w-0 items-center gap-3 text-body ${problem ? "text-need" : "text-slate"}`} role={problem ? "alert" : undefined}>
      {problem ? <MailWarning size={18} className="shrink-0" aria-hidden /> : <Mail size={18} className="shrink-0" aria-hidden />}
      <div className="min-w-0">
        <p className="truncate font-medium text-ink">{problem ? "Email needs attention" : mail.address}</p>
        <p className="break-words">
          {problem ? (
            mail.error
          ) : (
            <>
              Checked every {mail.everyMinutes === 60 ? "hour" : interval(mail.everyMinutes ?? 60)}
              {mail.checkedAt && `, last at ${short(mail.checkedAt)}`}
              {mail.nextAt && `, next at ${short(mail.nextAt)}`}
              {settingsLink && (
                <>
                  {". "}
                  <Link to="/settings" className="text-interstate underline-offset-2 hover:underline">
                    Change
                  </Link>
                </>
              )}
            </>
          )}
        </p>
        {!problem && Boolean(mail.leftOut?.length) && <p className="break-words text-meta">Not invoices, left out: {mail.leftOut!.join(", ")}</p>}
      </div>
      <button className="btn btn-sm shrink-0" onClick={check} disabled={checking}>
        <RefreshCw size={14} className={checking ? "animate-spin" : ""} aria-hidden /> Check now
      </button>
    </div>
  );
}
