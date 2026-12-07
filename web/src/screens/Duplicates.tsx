import { Columns2, Copy, UserCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { CHOICE } from "../components/ConfirmChoice";
import { money } from "../format";
import { useStore } from "../store";
import { LABEL } from "./Compare";

export function Duplicates() {
  const { invoices, groups } = useStore();
  const open = groups.filter((g) => !g.decision);
  const settled = groups.filter((g) => g.decision);

  return (
    <div className="px-3 py-4 sm:px-5 sm:py-5">
      <h1 className="text-[28px] font-bold leading-tight">Duplicates</h1>
      <p className="mt-0.5 text-slate">
        {open.length
          ? "Each group is held until you choose which invoice to keep."
          : "Nothing waiting. No look-alike invoices are held."}
      </p>

      {[
        { title: "Waiting for you", list: open },
        { title: "Decided", list: settled },
      ].map(
        ({ title, list }) =>
          list.length > 0 && (
            <section key={title} className="mt-4">
              <h2 className="mb-2 text-[14px] font-bold">{title}</h2>
              <ul className="panel divide-y divide-rule">
                {list.map((group) => {
                  const pair = group.members.flatMap((m) => invoices.find((i) => i.id === m.id) ?? []);
                  return (
                    <li key={group.id} className="flex flex-wrap items-center gap-x-5 gap-y-3 px-4 py-4">
                      <Copy size={18} strokeWidth={1.75} className="text-stop" aria-hidden />
                      <div className="min-w-60 flex-1">
                        <p className="font-semibold">{group.vendor}</p>
                        <p className="text-[13px] text-slate">{group.note}</p>
                      </div>
                      <dl className="money grid grid-cols-[auto_auto] gap-x-3 text-[13px]">
                        {pair.map((invoice, index) => (
                          <div key={invoice.id} className="contents">
                            <dt className="text-slate">
                              {index === 0 ? "Earlier" : "Newer"} {invoice.number}
                            </dt>
                            <dd className="text-right font-medium">{money(invoice.amount)}</dd>
                          </div>
                        ))}
                      </dl>
                      <div className="w-40 text-[13px]">
                        <p className="font-semibold text-stop">{LABEL[group.label]}</p>
                        <p className="money text-slate">{group.score} out of 100</p>
                      </div>
                      {group.decision ? (
                        <p className="flex w-48 items-center gap-1.5 text-[13px] text-slate">
                          {group.decision.waiting && <UserCheck size={15} aria-hidden />}
                          {group.decision.waiting ? "Waiting for approval" : CHOICE[group.decision.action].confirm}
                        </p>
                      ) : null}
                      <Link to={`/duplicates/${group.id}`} className={`btn ${group.decision ? "" : "btn-primary"}`}>
                        <Columns2 size={15} aria-hidden />
                        {group.decision ? "Open" : "Compare"}
                        <span className="sr-only"> {group.id}</span>
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </section>
          ),
      )}
    </div>
  );
}
