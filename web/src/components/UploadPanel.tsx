import { CircleCheck, CircleX, FileText, LoaderCircle, Upload, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useStore } from "../store";

interface Checked {
  file: File;
  problem: string | null;
}

const MAX_BYTES = 20 * 1024 * 1024;

/** The instant checks the browser can honestly make before anything is sent. */
async function check(files: File[]): Promise<Checked[]> {
  const seen = new Set<string>();
  const results: Checked[] = [];
  for (const file of files) {
    let problem: string | null = null;
    if (file.size === 0) problem = "The file is empty";
    else if (file.size > MAX_BYTES) problem = "Larger than 20 MB";
    else {
      const head = new TextDecoder().decode(await file.slice(0, 5).arrayBuffer());
      if (head !== "%PDF-") problem = "Not a PDF";
      else {
        const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
        const hash = [...new Uint8Array(digest)].join(",");
        if (seen.has(hash)) problem = "Same file as one above";
        seen.add(hash);
      }
    }
    results.push({ file, problem });
  }
  return results;
}

export function UploadPanel({ files, onClose }: { files: File[] | null; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [picked, setPicked] = useState<File[]>([]);
  const [rows, setRows] = useState<Checked[] | null>([]);
  const [over, setOver] = useState(false);
  const { upload } = useStore();
  const [sending, setSending] = useState(false);

  useEffect(() => {
    if (files && !dialog.current?.open) {
      setPicked(files);
      dialog.current?.showModal();
    } else if (!files) dialog.current?.close();
  }, [files]);

  useEffect(() => {
    let current = true;
    setRows(null);
    check(picked).then((result) => current && setRows(result));
    return () => {
      current = false;
    };
  }, [picked]);

  const good = rows?.filter((r) => !r.problem) ?? [];
  const submit = async (process: boolean) => {
    setSending(true);
    const ok = await upload(good.map((r) => r.file), process);
    setSending(false);
    if (ok) {
      setPicked([]);
      onClose();
    }
  };
  // Copy at once: the input's FileList empties when the input is reset.
  const add = (list: FileList | null) => {
    const added = [...(list ?? [])];
    setPicked((p) => [...p, ...added]);
  };

  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      onClick={(e) => e.target === dialog.current && onClose()}
      aria-labelledby="upload-title"
      className="m-0 ml-auto h-dvh max-h-none w-full max-w-md bg-paper p-0 text-ink shadow-float backdrop:bg-ink/30 open:flex open:flex-col open:animate-[slide-in_220ms_ease-out]"
    >
      <div className="flex items-center justify-between border-b border-rule px-5 py-3">
        <h2 id="upload-title" className="text-[16px] font-bold">
          Upload invoices
        </h2>
        <button className="btn size-9 px-0 pointer-coarse:size-11" aria-label="Close" onClick={onClose}>
          <X size={16} aria-hidden />
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-5">
        <button
          type="button"
          onClick={() => input.current?.click()}
          onDragEnter={() => setOver(true)}
          onDragLeave={() => setOver(false)}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            e.stopPropagation();
            setOver(false);
            add(e.dataTransfer.files);
          }}
          className={`flex w-full flex-col items-center gap-2 rounded-panel border border-dashed px-6 py-8 text-center transition-colors ${
            over ? "border-interstate bg-interstate-tint" : "border-edge hover:bg-dock"
          }`}
        >
          <Upload size={22} strokeWidth={1.75} className="text-interstate" aria-hidden />
          <span className="font-medium">Drop PDF invoices here</span>
          <span className="text-[13px] text-slate">or choose files, up to 20 MB each</span>
        </button>
        <input
          ref={input}
          type="file"
          accept="application/pdf,.pdf"
          multiple
          hidden
          onChange={(e) => {
            add(e.target.files);
            e.target.value = "";
          }}
        />

        {rows === null ? (
          <p className="mt-4 flex items-center gap-2 text-[13px] text-slate">
            <LoaderCircle size={15} className="animate-spin" aria-hidden /> Checking files
          </p>
        ) : (
          <ul className="mt-4 divide-y divide-rule" aria-live="polite">
            {rows.map(({ file, problem }, index) => (
              <li key={`${file.name}-${index}`} className="flex items-center gap-3 py-2.5">
                <FileText size={18} strokeWidth={1.75} className="shrink-0 text-slate" aria-hidden />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[13px] font-medium">{file.name}</p>
                  <p className={`flex items-center gap-1 text-[12px] ${problem ? "text-stop" : "text-ok"}`}>
                    {problem ? <CircleX size={13} aria-hidden /> : <CircleCheck size={13} aria-hidden />}
                    {problem ?? `PDF, ${Math.max(1, Math.round(file.size / 1024))} KB`}
                  </p>
                </div>
                <button
                  className="btn btn-sm px-2"
                  aria-label={`Remove ${file.name}`}
                  onClick={() => setPicked((p) => p.filter((_, n) => n !== index))}
                >
                  <X size={14} aria-hidden />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="border-t border-rule px-5 py-4">
        <p className="mb-3 text-[12px] text-slate">The same file sent twice is held for you to compare, never paid twice.</p>
        <div className="flex flex-wrap justify-end gap-2">
          <button className="btn" onClick={onClose}>
            Cancel
          </button>
          <button className="btn" disabled={!good.length || sending} onClick={() => submit(false)}>
            Add only
          </button>
          <button className="btn btn-primary" disabled={!good.length || sending} onClick={() => submit(true)}>
            {sending ? "Uploading" : `Upload and check ${good.length || ""}`}
          </button>
        </div>
      </div>
    </dialog>
  );
}
