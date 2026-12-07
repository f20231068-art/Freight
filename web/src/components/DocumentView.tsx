import { ExternalLink, FileWarning, Minus, Plus } from "lucide-react";
import { useState } from "react";
import type { Invoice } from "../types";

/** The uploaded file itself, page by page. */
export function DocumentView({ invoice }: { invoice: Invoice }) {
  const [zoom, setZoom] = useState(100);
  const [broken, setBroken] = useState(false);
  const pages = invoice.pages ?? 1;
  return (
    <div>
      <div className="mb-2 flex items-center justify-between gap-2 text-[12px] text-slate">
        <a
          href={`/api/invoices/${invoice.id}/file`}
          target="_blank"
          rel="noopener"
          className="inline-flex min-w-0 items-center gap-1 hover:text-interstate hover:underline"
        >
          <span className="truncate">{invoice.file}</span>
          <ExternalLink size={12} aria-hidden />
        </a>
        <span className="flex shrink-0 items-center gap-1">
          <button className="btn btn-sm px-2" aria-label="Zoom out" disabled={zoom <= 50} onClick={() => setZoom(zoom - 25)}>
            <Minus size={14} aria-hidden />
          </button>
          <span className="money w-11 text-center">{zoom}%</span>
          <button className="btn btn-sm px-2" aria-label="Zoom in" disabled={zoom >= 200} onClick={() => setZoom(zoom + 25)}>
            <Plus size={14} aria-hidden />
          </button>
        </span>
      </div>
      <div className="max-h-[80vh] overflow-auto rounded-[2px] border border-rule bg-paper">
        {broken ? (
          <p className="flex flex-col items-center gap-2 px-6 py-16 text-center text-[13px] text-slate">
            <FileWarning size={22} aria-hidden />
            This file cannot be shown as a page.
          </p>
        ) : (
          Array.from({ length: pages }, (_, i) => (
            <img
              key={i}
              src={`/api/invoices/${invoice.id}/pages/${i + 1}`}
              alt={`Page ${i + 1} of ${invoice.file}`}
              style={{ width: `${zoom}%`, maxWidth: "none" }}
              className="block border-b border-rule last:border-b-0"
              onError={() => setBroken(true)}
            />
          ))
        )}
      </div>
    </div>
  );
}
