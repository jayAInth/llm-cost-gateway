/**
 * The gateway's routing rules, running in the browser.
 *
 * Same algorithm as src/llm_gateway/router.py and the same rule file. router.test.ts checks this
 * copy against decisions that were written by the Python version.
 */
import rules from "../../src/llm_gateway/router_rules.json";

export const TIERS = ["small", "medium", "large"] as const;
export type Tier = (typeof TIERS)[number];

export interface RequestShape {
  text: string;
  input_tokens?: number;
  has_tools?: boolean;
  has_images?: boolean;
}

export interface Reason {
  id: string;
  points: number;
  text: string;
}

export interface Decision {
  tier: Tier;
  score: number;
  margin: number;
  reasons: Reason[];
}

interface Feature {
  id: string;
  points: number;
  min_hits?: number;
  max_hits: number;
  reason: string;
  pattern: string;
}

const features = (rules.features as Feature[]).map((feature) => ({
  ...feature,
  expression: new RegExp(feature.pattern, "g"),
}));

export const thresholds = rules.thresholds;

/** Count characters like Python does: an emoji is one character, not two. */
export function estimateTokens(text: string): number {
  return Math.ceil(Array.from(text).length / rules.chars_per_token);
}

function score(text: string): Reason[] {
  const lowered = text.toLowerCase();
  const reasons: Reason[] = [];
  for (const { id, points, min_hits = 1, max_hits, reason, expression } of features) {
    const hits = lowered.match(expression)?.length ?? 0;
    const units = Math.min(Math.floor(hits / min_hits), max_hits);
    if (units > 0) reasons.push({ id, points: points * units, text: reason });
  }
  const tokens = estimateTokens(text);
  const bucket = rules.length.findLast((entry) => tokens > entry.min_tokens);
  if (bucket) reasons.push({ id: "length", points: bucket.points, text: bucket.reason });
  return reasons;
}

function guards(shape: RequestShape): { tier: Tier; reason: Reason }[] {
  const limits = rules.guards;
  const tokens = shape.input_tokens ?? 0;
  const found: { tier: Tier; reason: Reason }[] = [];
  const add = (id: string, tier: string, text: string) =>
    found.push({ tier: tier as Tier, reason: { id, points: 0, text } });
  if (shape.has_tools) add("tools", limits.tools_min_tier, "request offers tools to the model");
  if (shape.has_images) add("images", limits.images_min_tier, "request contains non-text input");
  if (tokens > limits.medium_max_input_tokens)
    add("context", "large", "input is too long for the medium tier");
  else if (tokens > limits.small_max_input_tokens)
    add("context", "medium", "input is too long for the small tier");
  return found;
}

export function route(shape: RequestShape, smallFirst: boolean): Decision {
  const reasons = score(shape.text);
  const total = reasons.reduce((sum, reason) => sum + reason.points, 0);
  let tier: Tier = "small";
  if (smallFirst)
    reasons.push({
      id: "small_first",
      points: 0,
      text: "policy starts every prompt at the small tier",
    });
  else if (total >= thresholds.large) tier = "large";
  else if (total >= thresholds.medium) tier = "medium";
  const margin = smallFirst
    ? 0
    : Math.min(
        ...Object.values(thresholds).map((limit) =>
          total >= limit ? total - limit + 1 : limit - total,
        ),
      );
  for (const guard of guards(shape)) {
    if (TIERS.indexOf(guard.tier) > TIERS.indexOf(tier)) {
      tier = guard.tier;
      reasons.push(guard.reason);
    }
  }
  return { tier, score: total, margin, reasons };
}
