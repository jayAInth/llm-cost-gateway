import "server-only";
import type { z } from "zod";
import { LiveError } from "./errors";

export type Tier = "small" | "medium" | "large";
const env = (k: string) => process.env[k]?.trim() || undefined;

export function modelFor(tier?: Tier): string | undefined {
  return (tier && env(`LLM_MODEL_${tier.toUpperCase()}`)) || env("LLM_MODEL");
}
export function llmReady(): boolean {
  return Boolean(env("LLM_BASE_URL") && env("LLM_API_KEY") && (modelFor() || (modelFor("small") && modelFor("medium") && modelFor("large"))));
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

/** One structured model call. Retries once on a busy server or an unusable answer. Never leaks provider text. */
export async function askJson<S extends z.ZodType>(a: Ask<S>): Promise<{ data: z.infer<S>; usage: Usage }> {
  const model = modelFor(a.tier);
  if (!llmReady() || !model) throw new LiveError("not_configured");
  const deadline = Date.now() + (a.timeoutMs ?? 45_000);
  let last: LiveError = new LiveError("model_failed");
  for (let attempt = 0; attempt < 2; attempt++) {
    const left = deadline - Date.now();
    if (left < 1_000) break;
    if (attempt) await new Promise((r) => setTimeout(r, Math.min(800, left / 4)));
    const signal = AbortSignal.any([AbortSignal.timeout(Math.max(1, deadline - Date.now())), ...(a.signal ? [a.signal] : [])]);
    try {
      const res = await fetch(`${env("LLM_BASE_URL")!.replace(/\/$/, "")}/chat/completions`, {
        method: "POST",
        signal,
        redirect: "error",
        headers: { "content-type": "application/json", authorization: `Bearer ${env("LLM_API_KEY")}` },
        body: JSON.stringify({
          model,
          max_tokens: a.maxTokens ?? 4_000,
          messages: [
            { role: "system", content: a.system },
            { role: "user", content: a.user },
          ],
          response_format: { type: "json_schema", json_schema: { name: "answer", strict: true, schema: a.jsonSchema } },
        }),
      });
      if (!res.ok) {
        console.error("model call failed", res.status);
        last = new LiveError(res.status === 429 ? "model_busy" : "model_failed");
        if (res.status === 429 || res.status >= 500) continue;
        throw last;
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
        usage: { model, inputTokens: body?.usage?.prompt_tokens ?? 0, outputTokens: body?.usage?.completion_tokens ?? 0 },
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
