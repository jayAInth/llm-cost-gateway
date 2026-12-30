import resultsJson from "../../bench/results/results.json";
import semanticJson from "../../bench/results/semantic.json";
import type { Decision, Tier } from "./router";

export type Strategy =
  | "small_first_escalation"
  | "always_small"
  | "always_medium"
  | "router_escalation"
  | "always_large"
  | "oracle"
  | "router";
export type View = "as_answered" | "with_gateway_limits";
export type Split = "all" | "dev" | "test";
type Interval = [number, number];

export interface Summary {
  tasks: number;
  passed: number;
  pass_rate_ci95: Interval;
  usd_per_1000: number;
  usd_per_1000_ci95: Interval;
  versus_small_first: { usd_per_1000: number; ci95: Interval };
  mean_tokens: Record<Tier, [number, number]>;
  escalated: number;
}

export interface Prompt {
  id: string;
  level: "easy" | "medium" | "hard";
  split: "dev" | "test";
  prompt: string;
  check: string;
  expected: string | number | object | null;
  decision: Decision;
  answers: Record<
    Tier,
    { output: string; input_tokens: number; output_tokens: number; passed: boolean; detail: string }
  >;
  strategies: Record<View, Record<Strategy, { path: Tier[]; passed: boolean; usd: number }>>;
}

interface Results {
  about: {
    dates: string[];
    requests: number;
    tasks: number;
    wrong_answers: number;
    models: Record<Tier, string>;
    prices_usd_per_million: Record<Tier, [number, number]>;
    price_source: string;
    price_date: string;
    output_limits: Record<Tier, number>;
  };
  views: Record<View, Record<Split, Record<Strategy, Summary>>>;
  prompts: Prompt[];
}

export const results = resultsJson as unknown as Results;
export const semantic = semanticJson;

/** Without an escalation the plain router and the router with checks are the same line. */
export const STRATEGIES: { id: Strategy; name: string; note: string }[] = [
  {
    id: "small_first_escalation",
    name: "Small first, then check",
    note: "Gateway default. Moves up only when an answer is unusable.",
  },
  { id: "always_small", name: "Always small", note: "No gateway logic." },
  { id: "always_medium", name: "Always medium", note: "No gateway logic." },
  {
    id: "router_escalation",
    name: "Prompt rules, then check",
    note: "Guesses the tier from the prompt text.",
  },
  { id: "always_large", name: "Always large", note: "No gateway logic." },
  {
    id: "oracle",
    name: "Oracle",
    note: "Cheapest tier that solves each task. Only known in hindsight.",
  },
];

/** Monthly cost in dollars for a strategy, using its measured average tokens per prompt. */
export function monthlyCost(
  tokens: Summary["mean_tokens"],
  prices: Record<Tier, [number, number]>,
  promptsPerMonth: number,
): number {
  let perPrompt = 0;
  for (const tier of ["small", "medium", "large"] as const) {
    perPrompt += tokens[tier][0] * prices[tier][0] + tokens[tier][1] * prices[tier][1];
  }
  return (perPrompt * promptsPerMonth) / 1_000_000;
}

export function usd(value: number): string {
  const digits = value >= 100 ? 0 : value >= 1 ? 2 : value >= 0.01 ? 3 : 5;
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: Math.min(digits, 2),
    maximumFractionDigits: digits,
  }).format(value);
}

export const percent = (value: number): string => `${(value * 100).toFixed(1).replace(".0", "")}%`;
