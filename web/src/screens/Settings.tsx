import { Link } from "react-router-dom";
import { MailStatus } from "../components/MailStatus";
import { interval } from "../format";
import { useStore } from "../store";

export function Settings() {
  const { mail, loaded, send } = useStore();

  return (
    <div className="max-w-3xl px-3 py-4 sm:px-5 sm:py-5">
      <h1 className="text-page font-bold leading-tight">Settings</h1>

      <section className="panel mt-4 p-4 sm:p-5" aria-labelledby="mail">
        <h2 id="mail" className="text-section font-bold">
          Email intake
        </h2>
        {!loaded ? (
          <p className="mt-2 text-body">Loading</p>
        ) : !mail?.choices ? (
          <p className="mt-2 text-body">The server is out of date. Stop it and run python tasks.py start.</p>
        ) : (
          <>
            <label className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-body">
              <span className="font-medium">Check the inbox every</span>
              <select
                className="input w-40"
                value={mail.everyMinutes}
                onChange={(e) => {
                  const everyMinutes = Number(e.target.value);
                  void send("/api/mail/schedule", { everyMinutes }, `The inbox is now checked every ${interval(everyMinutes)}`, "PUT");
                }}
              >
                {mail.choices.map((minutes) => (
                  <option key={minutes} value={minutes}>
                    {minutes === 60 ? "1 hour" : interval(minutes)}
                  </option>
                ))}
              </select>
            </label>
            <p className="mt-1 text-meta text-slate">
              Changes save at once. The inbox is also checked each time the server starts.
            </p>
            {mail.state === "off" ? (
              <p className="mt-3 text-body">Email is not being read, because the server is not making outside calls.</p>
            ) : (
              <div className="mt-4 border-t border-rule pt-4">
                <MailStatus settingsLink={false} />
              </div>
            )}
          </>
        )}
      </section>

      <p className="mt-3 text-body text-slate">
        Rules for each order, such as the rate threshold, are set on its{" "}
        <Link to="/purchase-orders" className="text-interstate underline underline-offset-2">
          purchase order
        </Link>
        .
      </p>
    </div>
  );
}
