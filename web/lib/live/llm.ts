import "server-only";
import type { z } from "zod";
import { LiveError } from "./errors";

export type Tier = "small" | "medium" | "large";
const env = (k: string) => process.env[k]?.trim() || undefined;

/** One model at one provider. `LLM_*` is the first choice, `LLM_2_*` to `LLM_6_*` take over when it is full or down. */
export type Route = { base: string; key: string; model: string; extra: object; maxTokens: number; /** Slow or unreliable: only when the others are full for longer. */ spare: boolean };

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
    list.push({ base: base.replace(/\/$/, ""), key, model, extra: extraBody(`${p}EXTRA_BODY`), maxTokens: cap > 0 ? cap : Infinity, spare: env(`${p}SPARE`) === "1" });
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
const wait = (r: Route) => Math.max(0, (full.get(name(r)) ?? 0) - Date.now());
export const forgetFull = () => full.clear();

const pause = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((done) => {
    const t = setTimeout(done, ms);
    signal?.addEventListener("abort", () => (clearTimeout(t), done()), { once: true });
  });

/**
 * One call with all the models that may answer it: hands out the next one to try and how long it may take.
 * Free plans count per minute, so waiting a few seconds for a quick model beats a slow spare one.
 */
export class Tries {
  private error = new LiveError("model_failed");
  private readonly queue: Route[];
  private readonly spare: Route[];
  private readonly busy = new Set<Route>();
  private waits = 0;
  private before?: Route;

  constructor(
    private readonly list: Route[],
    private readonly deadline: number,
    private readonly signal?: AbortSignal,
  ) {
    const main = list.filter((r) => !r.spare);
    this.spare = list.filter((r) => r.spare && !wait(r));
    this.queue = main.filter((r) => !wait(r));
    for (const r of main) if (wait(r)) this.busy.add(r);
    if (list.length === 1 && this.queue[0]) this.queue.push(this.queue[0]); // a single model gets a second try
  }

  async next(): Promise<{ route: Route; ms: number } | undefined> {
    const route = this.queue.shift() ?? (await this.room()) ?? this.spare.shift();
    if (!route) return undefined;
    if (route === this.before && !this.busy.has(route)) await pause(Math.min(800, Math.max(0, this.deadline - Date.now()) / 4), this.signal);
    this.before = route;
    const left = this.deadline - Date.now();
    if (left < 1_000) return undefined;
    // A model that hangs must leave time for the ones after it.
    const more = this.spare.length > 0 || this.queue.some((r) => r !== route);
    return { route, ms: Math.floor(more ? Math.min(left, Math.max(8_000, left / 2)) : left) };
  }

  private async room(): Promise<Route | undefined> {
    const [soonest] = [...this.busy].sort((a, b) => wait(a) - wait(b));
    if (!soonest || this.waits >= 3) return undefined;
    const ms = wait(soonest);
    if (ms > 15_000 || Date.now() + ms > this.deadline - 6_000) return undefined;
    this.waits++;
    await pause(ms + 250, this.signal);
    return soonest;
  }

  /** Remembers a full model. Throws when another try would end the same way. */
  refused(res: Response, route: Route): void {
    console.error("model call failed", res.status, `model ${this.list.indexOf(route) + 1} of ${this.list.length}`);
    this.busy.delete(route);
    if (res.status === 429) {
      const s = Number(res.headers.get("retry-after"));
      full.set(name(route), Date.now() + Math.min(3_600, s > 0 ? s : 20) * 1_000);
      if (this.list.length > 1) this.busy.add(route);
    }
    this.error = new LiveError(res.status === 429 ? "model_busy" : "model_failed");
    // A wrong key or a request this model cannot take fails again here, but maybe not at another one.
    if (this.list.length === 1 && res.status !== 429 && res.status < 500) throw this.error;
  }
  failed(code: "bad_answer" | "model_failed" | "timeout"): void {
    this.error = new LiveError(code);
  }
  /** Why nothing answered. When all are full for longer than anybody waits, the free allowance of the day is gone. */
  reason(): LiveError {
    if (this.list.every((r) => wait(r) > 600_000)) return new LiveError("limit_global");
    return this.list.every((r) => wait(r)) ? new LiveError("model_busy") : this.error;
  }
}

/** Most characters one request may carry, for free plans that refuse long ones. Unlimited when not set. */
export const inputChars = () => (Number(env("LLM_INPUT_CHARS")) > 0 ? Number(env("LLM_INPUT_CHARS")) : Infinity);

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
  const deadline = Date.now() + (a.timeoutMs ?? 45_000);
  const tries = new Tries(list, deadline, a.signal);
  for (let t = await tries.next(); t; t = await tries.next()) {
    const { route } = t;
    const signal = AbortSignal.any([AbortSignal.timeout(t.ms), ...(a.signal ? [a.signal] : [])]);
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
        tries.refused(res, route);
        continue;
      }
      const body = await res.json();
      const text: unknown = body?.choices?.[0]?.message?.content;
      const parsed = a.schema.safeParse(parse(text));
      if (!parsed.success) {
        tries.failed("bad_answer");
        continue;
      }
      return {
        data: parsed.data,
        usage: { model: route.model, inputTokens: body?.usage?.prompt_tokens ?? 0, outputTokens: body?.usage?.completion_tokens ?? 0 },
      };
    } catch (e) {
      if (a.signal?.aborted) throw new LiveError("cancelled");
      if (e instanceof LiveError) throw e;
      tries.failed(e instanceof Error && e.name === "TimeoutError" ? "timeout" : "model_failed");
    }
  }
  if (a.signal?.aborted) throw new LiveError("cancelled");
  throw tries.reason();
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
