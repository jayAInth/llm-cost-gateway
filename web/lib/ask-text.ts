import "server-only";
import { LiveError } from "./live/errors";

type Ask = { model: string; system: string; user: string; maxTokens: number; deadline: number; signal: AbortSignal };
export type TextAnswer = { text: string; cut: boolean; inputTokens: number; outputTokens: number };

const count = (n: unknown) => (typeof n === "number" && Number.isFinite(n) && n > 0 ? Math.round(n) : 0);

/** Extra fields the operator wants in every call, such as a setting that turns long hidden reasoning off. */
function extraBody(): object {
  const text = process.env.LLM_EXTRA_BODY?.trim();
  if (!text) return {};
  try {
    const value: unknown = JSON.parse(text);
    if (value && typeof value === "object" && !Array.isArray(value)) return value;
  } catch {
    /* reported below */
  }
  console.error("LLM_EXTRA_BODY is not a JSON object");
  throw new LiveError("not_configured");
}

/**
 * One plain-text model call. The shared `askJson` is not used here because a JSON wrapper changes the
 * token count that the cost is based on, and because an answer that hits the length cap must be shown
 * as cut off instead of being thrown away. Never leaks provider text.
 */
export async function askText(a: Ask): Promise<TextAnswer> {
  const base = process.env.LLM_BASE_URL?.trim().replace(/\/$/, "");
  const key = process.env.LLM_API_KEY?.trim();
  if (!base || !key) throw new LiveError("not_configured");
  let last = new LiveError("timeout");
  for (let attempt = 0; attempt < 2; attempt++) {
    if (attempt) await new Promise((r) => setTimeout(r, 800));
    const left = a.deadline - Date.now();
    if (left < 1_000) break;
    try {
      const res = await fetch(`${base}/chat/completions`, {
        method: "POST",
        signal: AbortSignal.any([a.signal, AbortSignal.timeout(left)]),
        redirect: "error",
        headers: { "content-type": "application/json", authorization: `Bearer ${key}` },
        body: JSON.stringify({
          ...extraBody(),
          model: a.model,
          max_tokens: a.maxTokens,
          messages: [
            { role: "system", content: a.system },
            { role: "user", content: a.user },
          ],
        }),
      });
      if (!res.ok) {
        console.error("model call failed", res.status);
        last = new LiveError(res.status === 429 ? "model_busy" : "model_failed");
        if (res.status === 429 || res.status >= 500) continue;
        throw last;
      }
      const body = await res.json();
      const choice = body?.choices?.[0];
      const raw: unknown = choice?.message?.content;
      const cut = choice?.finish_reason === "length";
      // Some servers put the model's notes to itself in front of the answer.
      const text = typeof raw === "string" ? raw.replace(/^\s*<think>[\s\S]*?(<\/think>|$)/, "").trim() : "";
      if (!text && !cut) {
        last = new LiveError("model_failed");
        continue;
      }
      return { text, cut, inputTokens: count(body?.usage?.prompt_tokens), outputTokens: count(body?.usage?.completion_tokens) };
    } catch (e) {
      if (a.signal.aborted) throw new LiveError("cancelled");
      if (e instanceof LiveError) throw e;
      last = new LiveError(e instanceof Error && e.name === "TimeoutError" ? "timeout" : "model_failed");
      if (last.code === "timeout") break;
    }
  }
  throw last;
}
