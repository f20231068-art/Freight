import { Banknote, CircleCheck, CircleDashed, CircleX, Copy, Eye, LoaderCircle, Replace, Trash2, TriangleAlert } from "lucide-react";
import type { Status } from "../types";

export const STATUS = {
  ready: { word: "Ready to process", Icon: CircleDashed, tone: "bg-idle-tint text-idle" },
  processing: { word: "Processing", Icon: LoaderCircle, tone: "bg-idle-tint text-idle" },
  approved: { word: "Approved", Icon: CircleCheck, tone: "bg-ok-tint text-ok" },
  // Blue, so that money gone is never mistaken for money only approved.
  paid: { word: "Paid", Icon: Banknote, tone: "bg-interstate-tint text-interstate" },
  review: { word: "Needs review", Icon: Eye, tone: "bg-need-tint text-need" },
  exception: { word: "Exception", Icon: TriangleAlert, tone: "bg-need-tint text-need" },
  failed: { word: "Could not process", Icon: CircleX, tone: "bg-stop-tint text-stop" },
  rejected: { word: "Rejected", Icon: CircleX, tone: "bg-stop-tint text-stop" },
  held: { word: "Duplicate review", Icon: Copy, tone: "bg-stop-tint text-stop" },
  duplicate: { word: "Duplicate", Icon: Copy, tone: "bg-stop-tint text-stop" },
  superseded: { word: "Superseded", Icon: Replace, tone: "bg-idle-tint text-idle" },
  deleted: { word: "Deleted", Icon: Trash2, tone: "bg-idle-tint text-idle" },
} satisfies Record<Status, { word: string; Icon: typeof Copy; tone: string }>;

export function StatusPill({ status }: { status: Status }) {
  const { word, Icon, tone } = STATUS[status];
  return (
    <span
      className={`inline-flex h-6 items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 text-meta font-medium transition-colors ${tone}`}
    >
      <Icon size={13} strokeWidth={2} className={status === "processing" ? "animate-spin" : ""} aria-hidden />
      {word}
    </span>
  );
}
