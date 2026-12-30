"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { MESSAGES } from "./errors";
import type { Quota } from "./quota";
import type { LiveEvent } from "./route";

export type StepView = { id: string; label: string; state: "active" | "done" | "skipped"; done?: number; total?: number };
export type Failure = { code: string; message: string; field?: string };
type State<T> = { status: "idle" | "running" | "done" | "failed"; steps: StepView[]; parts: Record<string, unknown>; result?: T; error?: Failure };

/** Runs one live request and exposes its steps, result and errors. The form keeps its own input, so nothing is lost. */
export function useLive<T>(url: string) {
  const [state, set] = useState<State<T>>({ status: "idle", steps: [], parts: {} });
  const [quota, setQuota] = useState<Quota>();
  const [live, setLive] = useState<{ ready: boolean; message?: string; models?: Record<string, string> }>();
  const ctl = useRef<AbortController>(undefined);

  useEffect(() => {
    const c = new AbortController();
    fetch("/api/live", { signal: c.signal })
      .then((r) => r.json())
      .then((s) => {
        setLive({ ready: s.live, message: s.message, models: s.models });
        if (s.quota) setQuota(s.quota);
      })
      .catch(() => !c.signal.aborted && setLive({ ready: false, message: MESSAGES.not_configured }));
    return () => {
      c.abort();
      ctl.current?.abort();
    };
  }, []);

  const run = useCallback(
    async (input: unknown): Promise<T | undefined> => {
      ctl.current?.abort();
      const c = (ctl.current = new AbortController());
      const mine = (f: (s: State<T>) => State<T>) => ctl.current === c && set(f);
      set({ status: "running", steps: [], parts: {} });
      let result: T | undefined;
      let ended = false;
      const take = (line: string) => {
        if (!line.trim()) return;
        const e = JSON.parse(line) as LiveEvent<T>;
        if (e.type === "quota") setQuota(e.quota);
        else if (e.type === "step") {
          const { type: _, ...step } = e;
          mine((s) => ({ ...s, steps: s.steps.some((x) => x.id === step.id) ? s.steps.map((x) => (x.id === step.id ? step : x)) : [...s.steps, step] }));
        } else if (e.type === "part") {
          mine((s) => ({ ...s, parts: { ...s.parts, [e.id]: e.data } }));
        } else if (e.type === "result") {
          ended = true;
          result = e.data;
          mine((s) => ({ ...s, status: "done", result: e.data }));
        } else {
          ended = true;
          mine((s) => ({ ...s, status: "failed", error: { code: e.code, message: e.message, field: e.field } }));
        }
      };
      try {
        const res = await fetch(url, { method: "POST", signal: c.signal, headers: { "content-type": "application/json" }, body: JSON.stringify(input) });
        const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader();
        let rest = "";
        for (;;) {
          const { value, done } = await reader.read();
          rest += value ?? "";
          const lines = rest.split("\n");
          rest = done ? "" : lines.pop()!;
          lines.forEach(take);
          if (done) break;
        }
        if (!ended) throw new Error("ended early");
      } catch {
        const code = c.signal.aborted ? "cancelled" : "internal";
        if (!ended) mine((s) => ({ ...s, status: code === "cancelled" ? "idle" : "failed", error: { code, message: MESSAGES[code] } }));
      }
      return result;
    },
    [url],
  );
  const stop = useCallback(() => ctl.current?.abort(), []);
  const reset = useCallback(() => {
    ctl.current?.abort();
    set({ status: "idle", steps: [], parts: {} });
  }, []);
  return { ...state, quota, live, run, stop, reset };
}
