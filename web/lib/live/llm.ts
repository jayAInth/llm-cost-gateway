import "server-only";
import type { z } from "zod";
import { LiveError } from "./errors";

export type Tier = "small" | "medium" | "large";
const env = (k: string) => process.env[k]?.trim() || undefined;

/** One model at one provider. `LLM_*` is the first choice, `LLM_2_*` to `LLM_6_*` take over when it is full or down. */
export type Route = { base: string; key: string; model: string; extra: object; maxTokens: number };

export function routes(tier?: Tier): Route[] {
  const list: Route[] = [];
  for (const p of ["LLM_", "LLM_2_", "LLM_3_", "LLM_4_", "LLM_5_", "LLM_6_"]) {
    // Without an own address, a route is another model at the first provider.
    const own = env(`${p}BASE_URL`) ? p : "LLM_";
    const base = env(`${own}BASE_URL`);
    const key = env(`${own}API_KEY`);
    const model = (tier && env(`${p}MODEL_${tier.toUpperCase()}`)) || env(`${p}MODEL`);
    if (!base || !key || !model) continue;
    const cap = Number(env(`${p}MAX_TOKENS`));
    list.push({ base: base.replace(/\/$/, ""), key, model, extra: extraBody(`${p}EXTRA_BODY`), maxTokens: cap > 0 ? cap : Infinity });
  }
  return list;
}

/** Extra fields the operator wants in every call of a route, such as a setting that keeps hidden reasoning short. */
function extraBody(name: string): object {
  const text = env(name);
  if (!text) return {};
  try {
    const value: unknown = JSON.parse(text);
    if (value && typeof value === "object" && !Array.isArray(value)) return value;
  } catch {
    /* reported below */
  }
  console.error(`${name} is not a JSON object`);
  throw new LiveError("not_configured");
}

export function modelFor(tier?: Tier): string | undefined {
  return (tier && env(`LLM_MODEL_${tier.toUpperCase()}`)) || env("LLM_MODEL");
}
export function llmReady(): boolean {
  return routes().length > 0 || (["small", "medium", "large"] as const).every((t) => routes(t).length > 0);
}

// Kept on globalThis: route files are bundled separately and should share what they learned about full models.
const full = ((globalThis as Record<string, unknown>).__full ??= new Map()) as Map<string, number>;
const name = (r: Route) => `${r.base}|${r.model}`;
export const forgetFull = () => full.clear();

/** The routes to try in order. A model that said it is full is skipped until it has room again. A single one gets a second try. */
export function plan(list: Route[]): Route[] {
  const open = list.filter((r) => (full.get(name(r)) ?? 0) <= Date.now());
  const order = open.length ? open : list;
  return order.length === 1 ? [order[0]!, order[0]!] : order;
}

/** What to do after a refused call: remember a full model, and say whether the next route in the plan may be tried. */
export function refused(res: Response, order: Route[], i: number): { error: LiveError; goOn: boolean } {
  const route = order[i]!;
  if (res.status === 429) {
    const s = Number(res.headers.get("retry-after"));
    full.set(name(route), Date.now() + Math.min(3_600, s > 0 ? s : 20) * 1_000);
  }
  console.error("model call failed", res.status, `route ${i + 1} of ${order.length}`);
  const next = order[i + 1];
  // A wrong key or a request this model cannot take fails again on the same route, but not on another one.
  const goOn = Boolean(next) && (res.status === 429 || res.status >= 500 || name(next!) !== name(route));
  return { error: new LiveError(res.status === 429 ? "model_busy" : "model_failed"), goOn };
}

/** Free plans count per minute. When all are full but one has room again in a few seconds, waiting beats giving up. */
export async function waitForRoom(list: Route[], deadline: number, signal?: AbortSignal): Promise<Route | undefined> {
  const [next] = list.map((r) => ({ r, ms: (full.get(name(r)) ?? 0) - Date.now() })).sort((a, b) => a.ms - b.ms);
  if (!next || next.ms > 15_000 || Date.now() + next.ms > deadline - 6_000) return undefined;
  await new Promise<void>((done) => {
    const t = setTimeout(done, Math.max(0, next.ms) + 250);
    signal?.addEventListener("abort", () => (clearTimeout(t), done()), { once: true });
  });
  return next.r;
}

/** Every model is full for longer than a visitor would wait: the free allowance of the day is used up. */
export const usedUp = (list: Route[]) => list.every((r) => (full.get(name(r)) ?? 0) - Date.now() > 600_000);

/** Most characters one request may carry, for free plans that refuse long ones. Unlimited when not set. */
export const inputChars = () => (Number(env("LLM_INPUT_CHARS")) > 0 ? Number(env("LLM_INPUT_CHARS")) : Infinity);

/** Time for this try. A model that hangs must leave time for the ones after it. */
export function share(left: number, order: Route[], i: number): number {
  const next = order[i + 1];
  return next && name(next) !== name(order[i]!) ? Math.max(1, Math.floor(Math.min(left, Math.max(8_000, left * 0.5)))) : Math.max(1, Math.floor(left));
}

type Ask<S extends z.ZodType> = {
  system: string;
  user: string;
  schema: S;
  jsonSchema: Record<string, unknown>;
  tier?: Tier;
  maxTokens?: number;
  timeoutMs?: number;
  signal?: AbortSignal;
};
export type Usage = { model: string; inputTokens: number; outputTokens: number };

/** One structured model call. Goes on to the next model when one is full, down or unusable. Never leaks provider text. */
export async function askJson<S extends z.ZodType>(a: Ask<S>): Promise<{ data: z.infer<S>; usage: Usage }> {
  const list = routes(a.tier);
  if (!list.length) throw new LiveError("not_configured");
  const order = [...plan(list)];
  const deadline = Date.now() + (a.timeoutMs ?? 45_000);
  let last: LiveError = new LiveError("model_failed");
  for (const [i, route] of order.entries()) {
    if (i && order[i - 1] === route) await new Promise((r) => setTimeout(r, Math.min(800, Math.max(0, deadline - Date.now()) / 4)));
    const left = deadline - Date.now();
    if (left < 1_000) break;
    const signal = AbortSignal.any([AbortSignal.timeout(share(left, order, i)), ...(a.signal ? [a.signal] : [])]);
    try {
      const res = await fetch(`${route.base}/chat/completions`, {
        method: "POST",
        signal,
        redirect: "error",
        headers: { "content-type": "application/json", authorization: `Bearer ${route.key}` },
        body: JSON.stringify({
          ...route.extra,
          model: route.model,
          max_tokens: Math.min(a.maxTokens ?? 4_000, route.maxTokens),
          messages: [
            { role: "system", content: a.system },
            { role: "user", content: a.user },
          ],
          response_format: { type: "json_schema", json_schema: { name: "answer", strict: true, schema: a.jsonSchema } },
        }),
      });
      if (!res.ok) {
        const r = refused(res, order, i);
        last = r.error;
        if (r.goOn) continue;
        const room = res.status === 429 && i < list.length + 1 ? await waitForRoom(list, deadline, a.signal) : undefined;
        if (!room) throw usedUp(list) ? new LiveError("limit_global") : last;
        order.push(room);
        continue;
      }
      const body = await res.json();
      const text: unknown = body?.choices?.[0]?.message?.content;
      const parsed = a.schema.safeParse(parse(text));
      if (!parsed.success) {
        last = new LiveError("bad_answer");
        continue;
      }
      return {
        data: parsed.data,
        usage: { model: route.model, inputTokens: body?.usage?.prompt_tokens ?? 0, outputTokens: body?.usage?.completion_tokens ?? 0 },
      };
    } catch (e) {
      if (a.signal?.aborted) throw new LiveError("cancelled");
      if (e instanceof LiveError) throw e;
      last = new LiveError(e instanceof Error && e.name === "TimeoutError" ? "timeout" : "model_failed");
    }
  }
  throw last;
}

function parse(text: unknown): unknown {
  if (typeof text !== "string") return undefined;
  const bare = text.trim().replace(/^```(?:json)?\s*|\s*```$/g, "");
  try {
    return JSON.parse(bare);
  } catch {
    return undefined;
  }
}
