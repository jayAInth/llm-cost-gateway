"use client";
import { useEffect, useState } from "react";
import { type Check, NO_CHECK, wholeNumber } from "./checks";
import type { Prices, SavedTask, Verdicts } from "./decide";
import { EXAMPLES, exampleById } from "./examples";
import { type Answers, SIZES, type Size } from "./sizes";

/** One finished or stopped comparison of the visitor. */
export type Run = { id: string; task: string; answers: Answers; at: string; asked: Size[] };
/** What the compare page works on: the text, the settings and the verdicts. `run` is the comparison it shows. */
export type Desk = { task: string; volume: string; check: Check; verdicts: Verdicts; run?: string };
/** `desks` holds the state of each comparison by its id; "new" is the one not sent yet. */
export type Saved = { open: string; desks: Record<string, Desk>; runs: Run[]; prices: Prices; columns: Size[] };

export const NEW = "new";
export const EMPTY_DESK: Desk = { task: "", volume: "1,000", check: NO_CHECK, verdicts: {} };
/** More than a visitor can run in a day by default. Older ones make room. */
export const MAX_RUNS = 20;
const KEY = "llm-cost-gateway-2";
const START: Saved = { open: NEW, desks: {}, runs: [], prices: {}, columns: [...SIZES] };

/** State that survives a reload in this tab and disappears when the tab is closed. */
export function useSaved() {
  const [saved, set] = useState<Saved>(START);
  const [loaded, setLoaded] = useState(false);
  useEffect(() => {
    try {
      const old = JSON.parse(sessionStorage.getItem(KEY) ?? "null") as Partial<Saved> | null;
      if (old) set({ ...START, ...old });
    } catch {
      /* storage is blocked or damaged: start empty */
    }
    setLoaded(true);
  }, []);
  useEffect(() => {
    if (!loaded) return;
    try {
      sessionStorage.setItem(KEY, JSON.stringify(saved));
    } catch {
      /* the page works without it */
    }
  }, [saved, loaded]);
  return [saved, set, loaded] as const;
}

/** The desk with this id. An example that was never touched starts from its saved text and check. */
export function deskOf(saved: Saved, id: string): Desk {
  const x = exampleById(id);
  return saved.desks[id] ?? (x ? { ...EMPTY_DESK, task: x.task, check: x.check ?? NO_CHECK } : EMPTY_DESK);
}

/** Adds or updates a comparison while its answers arrive, and drops the oldest beyond the limit. */
export function withRun(s: Saved, run: Run, desk: Desk): Saved {
  const old = s.runs.some((r) => r.id === run.id);
  const runs = old ? s.runs.map((r) => (r.id === run.id ? run : r)) : [run, ...s.runs].slice(0, MAX_RUNS);
  const desks = old ? s.desks : { ...s.desks, [run.id]: desk };
  const gone = s.runs.filter((r) => !runs.some((x) => x.id === r.id)).map((r) => r.id);
  return { ...s, open: old ? s.open : run.id, runs, desks: Object.fromEntries(Object.entries(desks).filter(([id]) => !gone.includes(id))) };
}
export function withoutRun(s: Saved, id: string): Saved {
  const { [id]: _, ...desks } = s.desks;
  return { ...s, open: s.open === id ? NEW : s.open, desks, runs: s.runs.filter((r) => r.id !== id) };
}

export type Comparison = SavedTask & { title: string; date: string };
/** Every comparison the results page can show: the visitor's own first, then the saved examples. */
export function comparisons(s: Saved): Comparison[] {
  const row = (id: string, task: string, answers: Answers) => {
    const d = deskOf(s, id);
    return { id, task, answers, verdicts: d.verdicts, volume: wholeNumber(d.volume) ?? 1_000 };
  };
  return [
    ...s.runs.map((r) => ({ ...row(r.id, r.task, r.answers), title: firstLine(r.task), date: r.at })),
    ...EXAMPLES.map((x) => ({ ...row(x.id, x.task, x.answers), title: x.title, date: x.date, example: true })),
  ];
}
export const firstLine = (text: string) => text.trim().split("\n", 1)[0]!.slice(0, 120);
