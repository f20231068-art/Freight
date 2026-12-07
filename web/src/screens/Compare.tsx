import { ArrowLeft, Check, CircleCheck, CircleDashed, Lock, Minus, UserCheck, X } from "lucide-react";
import { motion } from "motion/react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ComparePage } from "../components/ComparePage";
import { DocumentView } from "../components/DocumentView";
import { CHOICE, ConfirmChoice } from "../components/ConfirmChoice";
import { PoLink } from "../components/PoLink";
import { StatusPill } from "../components/StatusPill";
import { money, when } from "../format";
import { useStore } from "../store";
import type { Action, Group, GroupOption, Invoice } from "../types";

export const LABEL = {
  certain: "Certain duplicate",
  probable: "Probable duplicate",
  possible: "Possible duplicate",
};

const SIDES = ["older", "newer"] as const;

/** What one invoice will become if `option` is confirmed, in words. */
const FATE_WORD = {
  rerun: { word: "Continues", keeps: true },
  paid: { word: "Stays paid", keeps: true },
  difference: { word: "Paid the difference only", keeps: true },
  superseded: { word: "Will not be paid", keeps: false },
  duplicate: { word: "Will not be paid", keeps: false },
  rejected: { word: "Will be rejected", keeps: false },
};

function Member({
  invoice,
  group,
  index,
  preview,
  onPreview,
  onChoose,
}: {
  invoice: Invoice;
  group: Group;
  index: 0 | 1;
  preview: GroupOption | null;
  onPreview: (action: Action | null) => void;
  onChoose: (action: Action) => void;
}) {
  const member = group.members[index];
  const find = (action: Action) => group.options.find((o) => o.action === action);
  const mine: Action = index === 0 ? "keep_older" : "keep_newer";
  const fate = preview ? FATE_WORD[preview.fate[invoice.id]] : null;
  const olderLocked = group.members[0].locked;
  const suggested = group.suggestion.action;

  const choice = (action: Action, label: string, hint: string, primary: boolean) =>
    find(action) && (
      <div>
        <button
          className={`btn h-11 w-full ${primary ? "btn-primary" : ""}`}
          onClick={() => onChoose(action)}
          onPointerEnter={() => onPreview(action)}
          onPointerLeave={() => onPreview(null)}
          onFocus={() => onPreview(action)}
          onBlur={() => onPreview(null)}
        >
          {primary ? <CircleCheck size={16} aria-hidden /> : null}
          {label}
        </button>
        <p className="mt-1 text-center text-[12px] text-slate">
          {suggested === action && <strong className="font-semibold text-ink">Suggested. </strong>}
          {hint}
        </p>
      </div>
    );

  return (
    <section
      aria-label={index === 0 ? "Earlier invoice" : "Newer invoice"}
      className={`panel flex flex-col gap-3 p-4 transition-[box-shadow,opacity] duration-200 ${
        fate?.keeps ? "shadow-[0_0_0_2px_var(--color-interstate)]" : ""
      } ${fate && !fate.keeps ? "opacity-55" : ""}`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-[12px] text-slate">{index === 0 ? "Earlier" : "Newer"}</p>
          <h2 className="truncate text-[16px] font-bold">
            <Link to={`/invoices/${invoice.id}`} className="underline-offset-2 hover:underline">
              {invoice.number}
            </Link>
          </h2>
        </div>
        {fate ? (
          <span
            className={`inline-flex h-6 items-center gap-1 rounded-full px-2.5 text-[12px] font-semibold ${
              fate.keeps ? "bg-interstate-tint text-interstate" : "bg-idle-tint text-idle"
            }`}
          >
            {fate.keeps ? <Check size={13} aria-hidden /> : <X size={13} aria-hidden />}
            {fate.word}
          </span>
        ) : (
          <StatusPill status={invoice.status} />
        )}
      </div>

      <p className="money font-display text-[28px] font-bold leading-none">{money(invoice.amount)}</p>
      <dl className="grid grid-cols-[76px_minmax(0,1fr)] gap-y-0.5 text-[12px]">
        <dt className="text-slate">Received</dt>
        <dd className="money">{when(invoice.received)}</dd>
        <dt className="text-slate">{group.decision ? "Before" : "Now"}</dt>
        <dd>{member.was}</dd>
        {invoice.po && (
          <>
            <dt className="text-slate">PO</dt>
            <dd>
              <PoLink po={invoice.po} from={invoice.id} />
            </dd>
          </>
        )}
      </dl>

      {!group.decision && (
        <div className="mt-auto space-y-2">
          {member.locked && (
            <p className="flex h-11 items-center justify-center gap-2 rounded-control bg-idle-tint text-[13px] text-idle">
              <Lock size={15} aria-hidden /> Already paid, so it cannot be removed
            </p>
          )}
          {!olderLocked &&
            choice(
              mine,
              index === 0 ? "Keep the earlier one" : "Keep the newer one",
              index === 0 ? "The newer one will not be paid" : "The earlier one will not be paid",
              suggested === mine || suggested === null,
            )}
          {olderLocked && index === 1 && (
            <>
              {choice("keep_older", "Remove this copy", "The paid invoice stands", suggested === "keep_older")}
              {choice("pay_difference", "Pay only the difference", `${money(group.difference)} more`, suggested === "pay_difference")}
            </>
          )}
        </div>
      )}
    </section>
  );
}

function Evidence({ group }: { group: Group }) {
  const changes = group.diff.filter((r) => r.status !== "same");
  const same = group.diff.length - changes.length;
  return (
    <div className="space-y-3">
      <section aria-labelledby="different" className="panel p-4">
        <h2 id="different" className="text-[14px] font-bold">
          What is different
        </h2>
        {changes.length === 0 ? (
          <p className="mt-1 text-[13px]">Nothing. All {same} charges and the total are the same.</p>
        ) : (
          <>
            <ul className="money mt-2 space-y-1.5 text-[13px]">
              {changes.map((r) => (
                <li key={r.description} className="rounded-control bg-need-tint px-2.5 py-1.5">
                  <span className="flex justify-between gap-3">
                    <span className="font-medium">{r.description}</span>
                    <span className="font-semibold">{money(r.newer ?? r.older)}</span>
                  </span>
                  <span className="text-[12px] text-need">
                    {r.status === "added" && "Added on the newer one"}
                    {r.status === "removed" && "Missing from the newer one"}
                    {r.status === "changed" && `Was ${money(r.older)} on the earlier one`}
                  </span>
                </li>
              ))}
            </ul>
            <p className="money mt-2 flex justify-between border-t border-rule pt-2 text-[13px] font-semibold">
              <span>Total difference</span>
              <span>{money(group.difference)}</span>
            </p>
            <p className="mt-1 text-[12px] text-slate">
              {same} other {same === 1 ? "charge is" : "charges are"} the same.
            </p>
          </>
        )}
      </section>

      <section aria-labelledby="why" className="panel p-4">
        <h2 id="why" className="text-[14px] font-bold">
          Why they were flagged
        </h2>
        <p className="money mt-0.5 text-[12px] text-slate">
          {group.score} out of 100. 60 or more holds both. {group.rules.join(", ")}
        </p>
        <span className="mt-2 block h-1.5 overflow-hidden rounded-full bg-dock" aria-hidden>
          <motion.span
            className="block h-full rounded-full bg-stop"
            initial={{ width: 0 }}
            animate={{ width: `${group.score}%` }}
            transition={{ duration: 0.6, ease: "easeOut" }}
          />
        </span>
        <ul className="mt-3 space-y-2">
          {group.signals.map((s) => (
            <li key={s.key} className="grid grid-cols-[16px_minmax(0,1fr)_auto] gap-x-2 text-[12px]">
              <span className="pt-0.5">
                {!s.available ? (
                  <CircleDashed size={14} className="text-slate" aria-label="Not available" />
                ) : s.earned ? (
                  <Check size={14} className="text-stop" aria-label="Matches" />
                ) : (
                  <Minus size={14} className="text-slate" aria-label="Does not match" />
                )}
              </span>
              <span className={s.earned ? "" : "text-slate"}>
                <span className="font-medium">{s.label}</span>
                <span className="block text-slate">{s.detail}</span>
              </span>
              <span className="money text-slate">{s.available ? `+${s.earned}` : ""}</span>
            </li>
          ))}
        </ul>
        {group.signals.reduce((sum, s) => sum + s.earned, 0) > 100 && (
          <p className="mt-2 text-[12px] text-slate">The score stops at 100.</p>
        )}
      </section>
    </div>
  );
}

export function Compare() {
  const { id } = useParams();
  const { invoices, groups, send, me, loaded } = useStore();
  const [shown, setShown] = useState<"original" | "values">("original");
  const [chosen, setChosen] = useState<Action | null>(null);
  const [preview, setPreview] = useState<Action | null>(null);
  const group = groups.find((g) => g.id === id);

  if (!group)
    return (
      <div className="p-5">
        <h1 className="text-[20px] font-bold">{loaded ? "That group is not here" : "Loading"}</h1>
        <Link to="/duplicates" className="btn mt-3">
          Back to Duplicates
        </Link>
      </div>
    );

  const pair = group.members.map((m) => invoices.find((i) => i.id === m.id)!);
  const option = (action: Action | null) => group.options.find((o) => o.action === action) ?? null;
  const previewed = option(preview ?? chosen);
  const others = (["keep_both", "discard_all"] as const).filter((a) => option(a));
  const next = groups.find((g) => g.id !== group.id && !g.decision);
  const done = group.decision;

  return (
    <div className="px-3 py-4 sm:px-5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Link to="/duplicates" className="btn btn-sm">
          <ArrowLeft size={14} aria-hidden /> Duplicates
        </Link>
        <h1 className="text-[20px] font-bold">{group.vendor}: same invoice twice?</h1>
        <span className="rounded-full bg-stop-tint px-2.5 py-0.5 text-[12px] font-semibold text-stop">
          {LABEL[group.label]}
        </span>
        <span className="money text-[12px] text-slate">Group {group.id}</span>
      </div>

      {done ? (
        <motion.div
          initial={{ opacity: 0, y: -6 }}
          animate={{ opacity: 1, y: 0 }}
          role="status"
          className={`mt-3 flex flex-wrap items-center gap-3 rounded-panel px-4 py-3 ${
            done.waiting ? "bg-need-tint text-need" : "bg-ok-tint text-ok"
          }`}
        >
          {done.waiting ? <UserCheck size={20} aria-hidden /> : <CircleCheck size={20} aria-hidden />}
          <p className="min-w-0 flex-1">
            <strong className="font-semibold">
              {done.waiting ? "Waiting for a second approver: " : "Settled: "}
              {CHOICE[done.action].confirm.toLowerCase()}.
            </strong>{" "}
            {done.by}, {done.reason.toLowerCase()}.{done.note && ` “${done.note}”`}
          </p>
          {done.waiting && done.by !== me && (
            <button className="btn btn-sm btn-primary" onClick={() => send(`/api/groups/${group.id}/second`, { accept: true }, "Approved and applied")}>
              Approve as {me}
            </button>
          )}
          {done.waiting && (
            <button className="btn btn-sm" onClick={() => send(`/api/groups/${group.id}/second`, { accept: false }, "Sent back")}>
              {done.by === me ? "Withdraw" : "Send back"}
            </button>
          )}
          {done.waiting && done.by === me && <span className="w-full text-[12px]">Switch the name at the top right to a different person to approve.</span>}
          <Link to={next ? `/duplicates/${next.id}` : "/duplicates"} className="btn btn-sm">
            {next ? "Next group" : "Back to Duplicates"}
          </Link>
        </motion.div>
      ) : (
        <div className="panel mt-3 px-4 py-3">
          <p className="max-w-[90ch] text-[16px] leading-snug">{group.note}</p>
          <p className="mt-1.5 text-[13px] text-slate">
            <strong className="font-semibold text-ink">
              {group.suggestion.action
                ? `Suggested: ${group.suggestion.action === "keep_older" && group.members[0].locked ? "remove the new copy" : CHOICE[group.suggestion.action].confirm.toLowerCase()}.`
                : "No suggestion."}
            </strong>{" "}
            {group.suggestion.why} Nothing happens until you choose.
          </p>
        </div>
      )}

      <div className="mt-3 grid items-start gap-3 xl:grid-cols-[minmax(0,1fr)_320px]">
        <div className="min-w-0">
          <div className="grid gap-3 md:grid-cols-2">
            {SIDES.map((side, index) => (
              <Member
                key={side}
                invoice={pair[index]}
                group={group}
                index={index as 0 | 1}
                preview={done ? null : previewed}
                onPreview={setPreview}
                onChoose={setChosen}
              />
            ))}
          </div>

          {!done && others.length > 0 && (
            <div className="mt-3 flex flex-wrap items-center gap-2 text-[13px]">
              <span className="text-slate">Neither button fits?</span>
              {others.map((action) => (
                <button
                  key={action}
                  className="btn btn-sm"
                  onClick={() => setChosen(action)}
                  onPointerEnter={() => setPreview(action)}
                  onPointerLeave={() => setPreview(null)}
                  onFocus={() => setPreview(action)}
                  onBlur={() => setPreview(null)}
                >
                  {action === "keep_both" ? "Not duplicates, keep both" : "Reject both, ask for one clean invoice"}
                </button>
              ))}
            </div>
          )}

          <div className="mb-1.5 mt-4 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-[14px] font-bold">The two documents</h2>
            <div className="flex gap-1" role="group" aria-label="How to show them">
              {(["original", "values"] as const).map((v) => (
                <button key={v} aria-pressed={shown === v} className={`btn btn-sm ${shown === v ? "btn-primary" : ""}`} onClick={() => setShown(v)}>
                  {v === "original" ? "Original files" : "Highlight differences"}
                </button>
              ))}
            </div>
          </div>
          {shown === "values" && (
            <p className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-slate">
              <span className="flex items-center gap-1.5">
                <span className="size-3 rounded-[3px] bg-interstate-tint ring-1 ring-interstate/40" /> Same on both
              </span>
              <span className="flex items-center gap-1.5">
                <span className="size-3 rounded-[3px] bg-need-tint ring-1 ring-need/50" /> Different
              </span>
              <span>Built from the values read from each file.</span>
            </p>
          )}
          <div className="grid gap-3 md:grid-cols-2">
            {SIDES.map((side, index) =>
              shown === "original" ? (
                <DocumentView key={`${side}-${pair[index].id}`} invoice={pair[index]} />
              ) : (
                <ComparePage key={side} invoice={pair[index]} group={group} side={side} />
              ),
            )}
          </div>
        </div>

        <Evidence group={group} />
      </div>

      <ConfirmChoice
        option={option(chosen)}
        olderPaid={group.members[0].locked}
        onClose={() => setChosen(null)}
        onConfirm={(reason, note) => {
          const action = chosen!;
          const second = option(action)!.secondApprover.length > 0;
          setChosen(null);
          setPreview(null);
          void send(`/api/groups/${group.id}/resolve`, { action, reason, note }, second ? "Sent for a second approval" : `${group.id} settled`);
        }}
      />
    </div>
  );
}
