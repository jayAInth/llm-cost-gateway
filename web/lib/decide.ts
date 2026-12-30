import priceList from "@/data/prices.json";
import { type Answers, LABEL, SIZES, type Size } from "./sizes";

/** US dollars per million tokens, as typed. */
export type PriceText = { input: string; output: string };
export type Prices = Record<string, PriceText>;
export type Verdicts = Partial<Record<Size, boolean>>;
export const PRICE_LIST = priceList.models as { model: string; input: number; output: number; source: string; date: string }[];

export const listed = (model: string) => PRICE_LIST.find((p) => p.model === model);
export function priceText(model: string, own: Prices): PriceText {
  const p = listed(model);
  return own[model] ?? (p ? { input: String(p.input), output: String(p.output) } : { input: "", output: "" });
}
/** Accepts "0.5" and "0,5". Null when empty or not a sensible price. */
export function parsePrice(text: string): number | null {
  const t = text.trim().replace(",", ".");
  return /^(\d+\.?\d*|\.\d+)$/.test(t) && Number(t) <= 10_000 ? Number(t) : null;
}

/** Dollars for one task, or undefined when the price or the token count is missing. */
export function costOf(answers: Answers, size: Size, own: Prices): number | undefined {
  const a = answers[size];
  if (!a || a.problem || a.outputTokens <= 0) return undefined;
  const p = priceText(a.model, own);
  const [i, o] = [parsePrice(p.input), parsePrice(p.output)];
  return i === null || o === null ? undefined : (a.inputTokens * i + a.outputTokens * o) / 1_000_000;
}
export type Costs = Partial<Record<Size, number>>;
export const costsOf = (answers: Answers, own: Prices): Costs =>
  Object.fromEntries(SIZES.map((s) => [s, costOf(answers, s, own)]).filter(([, c]) => c !== undefined));

export type Advice = {
  kind: "judge" | "none" | "pick";
  size?: Size;
  /** Per task, compared with Large. Undefined when a price is missing or Large itself is the pick. */
  saving?: number;
  /** Cheaper or smaller answers the visitor has not judged yet. */
  open: Size[];
};

/** Turns the visitor's own verdicts into a choice. It never judges an answer itself. */
export function advise(answers: Answers, verdicts: Verdicts, costs: Costs): Advice {
  const usable = SIZES.filter((s) => answers[s] && !answers[s].problem);
  const accepted = usable.filter((s) => verdicts[s]);
  const unjudged = usable.filter((s) => verdicts[s] === undefined);
  if (!accepted.length) return unjudged.length || !usable.length ? { kind: "judge", open: unjudged } : { kind: "none", open: [] };
  // A smaller model can cost more if it writes much more, so price decides when every price is known.
  const known = accepted.every((s) => costs[s] !== undefined);
  const size = known ? accepted.reduce((a, b) => (costs[b]! < costs[a]! ? b : a)) : accepted[0]!;
  const mine = costs[size];
  const open = unjudged.filter((s) => (mine !== undefined && costs[s] !== undefined ? costs[s] < mine : SIZES.indexOf(s) < SIZES.indexOf(size)));
  const saving = size !== "large" && mine !== undefined && costs.large !== undefined ? costs.large - mine : undefined;
  return { kind: "pick", size, saving, open };
}

/** The amount as `usd` shows it, so that a difference on the page matches the two prices next to it. */
const shown = (v: number) => (v >= 1_000 ? Math.round(v) : v >= 0.1 ? Math.round(v * 100) / 100 : v);
export function monthlySaving(costs: Costs, size: Size, times: number): number | undefined {
  const [mine, large] = [costs[size], costs.large];
  return mine === undefined || large === undefined ? undefined : shown(large * times) - shown(mine * times);
}

export function usd(value: number): string {
  const v = Math.abs(value);
  const digits = v === 0 || v >= 1_000 ? 0 : v >= 0.1 ? 2 : Math.min(6, 1 - Math.floor(Math.log10(v)));
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: Math.min(digits, 2), maximumFractionDigits: digits }).format(value);
}

export type SavedTask = { id: string; task: string; volume: number; answers: Answers; verdicts: Verdicts; example?: boolean };

const HEAD = ["Task", "Times per month", ...SIZES.map((s) => `${LABEL[s]} accepted`), ...SIZES.map((s) => `${LABEL[s]} USD per month (estimate)`), "Choice", "Model", "Saving vs Large, USD per month (estimate)", "Source"];

/** One header row and one row per task. Missing values stay empty instead of becoming zero. */
export function tableRows(tasks: SavedTask[], own: Prices): string[][] {
  return [
    HEAD,
    ...tasks.map((t) => {
      const costs = costsOf(t.answers, own);
      const a = advise(t.answers, t.verdicts, costs);
      const money = (n?: number) => (n === undefined ? "" : (n * t.volume).toFixed(4));
      return [
        t.task,
        String(t.volume),
        ...SIZES.map((s) => (t.verdicts[s] === undefined ? "" : t.verdicts[s] ? "yes" : "no")),
        ...SIZES.map((s) => money(costs[s])),
        a.size ? LABEL[a.size] : a.kind === "none" ? "none" : "",
        a.size ? t.answers[a.size]!.model : "",
        money(a.saving),
        t.example ? "saved example" : "own comparison",
      ];
    }),
  ];
}
// A cell that starts like a formula would run in a spreadsheet. Plain numbers, also negative ones, stay numbers.
const safe = (c: string) => (/^[=+\-@\t\r]/.test(c) && !/^-?\d+(\.\d+)?$/.test(c) ? `'${c}` : c);
export const toCsv = (rows: string[][]) => `\uFEFF${rows.map((r) => r.map((c) => `"${safe(c).replaceAll('"', '""')}"`).join(",")).join("\r\n")}\r\n`;
export const toTsv = (rows: string[][]) => rows.map((r) => r.map((c) => safe(c.replace(/\s+/g, " "))).join("\t")).join("\n");
