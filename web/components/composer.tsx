"use client";
import { ArrowUp, ListChecks, Square } from "lucide-react";
import Link from "next/link";
import { type FormEvent, type RefObject, useEffect, useState } from "react";
import { type Check, wholeNumber } from "@/lib/checks";
import { MAX_TASK } from "@/lib/sizes";
import { Panel } from "./ui";

type Props = {
  field: RefObject<HTMLTextAreaElement | null>;
  task: string;
  check: Check;
  running: boolean;
  hasResult: boolean;
  /** Live answers are off or used up: the reason, in words. */
  off?: string;
  problem?: string;
  failure?: string;
  info?: string;
  quota?: { remaining: number; limit: number };
  onTask: (t: string) => void;
  onCheck: (c: Check) => void;
  onSubmit: () => void;
  onStop: () => void;
};

/** The one prompt box for all columns. With a result on screen it stays low until it is used. */
export function Composer(p: Props) {
  const [open, setOpen] = useState(false);
  const over = p.task.trim().length - MAX_TASK;
  // Closing on "click" and not on "blur": a button must not move away under the pointer between press and release.
  useEffect(() => {
    const close = (e: MouseEvent) => !(e.target as Element).closest?.(".composer, .panel") && setOpen(false);
    document.addEventListener("click", close);
    return () => document.removeEventListener("click", close);
  }, []);
  const send = () => {
    p.onSubmit();
    setOpen(false);
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    send();
  };
  const message = p.problem ?? p.failure;
  return (
    <form className={`composer${p.hasResult && !open && !message ? " low" : ""}`} onSubmit={submit} noValidate>
      {message && (
        <p id="task-error" className="note bad" role="alert">
          {message}
        </p>
      )}
      {!message && p.off && !p.running && <p className="note warn">{p.off}</p>}
      {!message && !p.off && p.info && (
        <p className="note" role="status">
          {p.info}
        </p>
      )}
      <div className="box">
        <label htmlFor="task" className="sr">
          Your task
        </label>
        <textarea
          id="task"
          ref={p.field}
          rows={2}
          value={p.task}
          placeholder="Paste one typical task, with the text it should work on"
          onChange={(e) => (setOpen(true), p.onTask(e.target.value))}
          onClick={() => setOpen(true)}
          onKeyDown={(e) => {
            // On a phone, Return makes a new line, because there is no Shift+Return.
            if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing || matchMedia("(pointer: coarse)").matches) return;
            e.preventDefault();
            if (!p.off) send();
          }}
          aria-describedby={message ? "task-error" : undefined}
          aria-invalid={Boolean(p.problem) || over > 0}
        />
        <div className="box-row">
          <CheckMenu check={p.check} onChange={p.onCheck} />
          <span className="count">
            {over > 0 ? (
              <span className="bad">{over.toLocaleString("en-US")} characters too many</span>
            ) : over > -400 ? (
              `${(-over).toLocaleString("en-US")} characters left`
            ) : p.quota && !p.off ? (
              `${p.quota.remaining} of ${p.quota.limit} left today`
            ) : null}
          </span>
          {p.running && (
            <button type="button" className="button" onClick={p.onStop}>
              <Square size={14} fill="currentColor" /> Stop
            </button>
          )}
          <button type="submit" className="send" disabled={p.running || Boolean(p.off)} aria-label={p.running ? "Comparing" : "Compare answers"} title="Enter compares, Shift and Enter makes a new line">
            <span>{p.running ? "Comparing" : "Compare"}</span>
            {p.running ? <span className="spinner" /> : <ArrowUp size={18} />}
          </button>
        </div>
      </div>
      <p className="fine">
        Your text goes to an AI service to create the answers. We do not store it. Do not enter personal or confidential data. <Link href="/privacy">Privacy</Link>
      </p>
    </form>
  );
}

function CheckMenu({ check, onChange }: { check: Check; onChange: (c: Check) => void }) {
  const badLength = check.maxLength.trim() !== "" && wholeNumber(check.maxLength) === null;
  const active = [check.json, check.contains.trim() !== "", check.maxLength.trim() !== ""].filter(Boolean).length;
  return (
    <Panel
      title="Automatic check"
      align="start"
      trigger={
        <button type="button" className={`button quiet${active ? " on" : ""}`}>
          <ListChecks size={16} /> Check{active > 0 && <span className="badge">{active}</span>}
          <span className="sr">{active ? "rules on" : "the answers automatically"}</span>
        </button>
      }
    >
      <p className="muted">For rules a computer can test. It says nothing about whether an answer is right.</p>
      <div className="field">
        <label htmlFor="contains">Must contain</label>
        <input id="contains" value={check.contains} maxLength={200} onChange={(e) => onChange({ ...check, contains: e.target.value })} />
      </div>
      <div className="field">
        <label htmlFor="max-length">At most this many characters</label>
        <input
          id="max-length"
          inputMode="numeric"
          value={check.maxLength}
          aria-invalid={badLength}
          aria-describedby={badLength ? "max-length-error" : undefined}
          onChange={(e) => onChange({ ...check, maxLength: e.target.value })}
        />
        {badLength && (
          <p id="max-length-error" className="error">
            Enter a whole number, such as 600.
          </p>
        )}
      </div>
      <label className="tick">
        <input type="checkbox" checked={check.json} onChange={(e) => onChange({ ...check, json: e.target.checked })} />
        Must be valid JSON, a data format that other software reads
      </label>
    </Panel>
  );
}
