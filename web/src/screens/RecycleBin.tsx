import { Trash2 } from "lucide-react";
import { Link } from "react-router-dom";
import { ReasonButton } from "../components/ReasonButton";
import { money, when } from "../format";
import { useStore } from "../store";

/** Deleted invoices. They are kept, never compared with new ones, and can come back. */
export function RecycleBin() {
  const { bin, send } = useStore();

  return (
    <div className="px-3 py-4 sm:px-5 sm:py-5">
      <h1 className="text-page font-bold leading-tight">Recycle bin</h1>
      <p className="mt-2 text-body text-slate">
        Deleted invoices stay here. They are left out of every list, PO balance and duplicate check. Restoring one checks it again from the start.
      </p>

      <div className="panel mt-4 overflow-hidden">
        {bin.length === 0 ? (
          <div className="flex flex-col items-center gap-2 px-4 py-12 text-center text-slate">
            <Trash2 size={22} aria-hidden />
            <p>The recycle bin is empty. Delete an invoice from its page and it appears here.</p>
          </div>
        ) : (
          <ul className="divide-y divide-rule">
            {bin.map((i) => (
              <li key={i.id} className="flex flex-wrap items-start gap-x-5 gap-y-2 px-4 py-3">
                <div className="w-52 min-w-0">
                  <p className="truncate font-medium">{i.vendor === i.file ? "Vendor not read" : i.vendor}</p>
                  <p className="truncate text-body">
                    <Link to={`/invoices/${i.id}`} className="text-interstate underline-offset-2 hover:underline">
                      {i.number ?? i.file}
                    </Link>
                  </p>
                </div>
                <p className="money w-28 text-right">{i.amount ? money(i.amount) : "—"}</p>
                <div className="min-w-0 flex-1 text-body">
                  <p>
                    Deleted {i.deletedAt ? when(i.deletedAt) : ""} by {i.deletedBy}
                    {i.deletedFrom && <span className="text-slate"> · was {i.deletedFrom.replace(/_/g, " ")}</span>}
                  </p>
                  <p className="text-slate">{i.deletedReason}</p>
                </div>
                <ReasonButton
                  label="Restore"
                  reasons={["Deleted by mistake", "Needed after all"]}
                  onChoose={(reason) => send(`/api/invoices/${i.id}/restore`, { reason }, `${i.number ?? i.file} restored and checked again`)}
                />
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
