import "server-only";
import { LiveError } from "./live/errors";
import { plan, refused, routes, share, type Tier, waitForRoom } from "./live/llm";

type Ask = { size: Tier; system: string; user: string; maxTokens: number; deadline: number; signal: AbortSignal };
export type TextAnswer = { model: string; text: string; cut: boolean; inputTokens: number; outputTokens: number };

const count = (n: unknown) => (typeof n === "number" && Number.isFinite(n) && n > 0 ? Math.round(n) : 0);

/**
 * One plain-text model call. The shared `askJson` is not used here because a JSON wrapper changes the
 * token count that the cost is based on, and because an answer that hits the length cap must be shown
 * as cut off instead of being thrown away. Never leaks provider text.
 */
export async function askText(a: Ask): Promise<TextAnswer> {
  const list = routes(a.size);
  const order = [...plan(list)];
  if (!order[0]) throw new LiveError("not_configured");
  let last = new LiveError("timeout");
  for (const [i, route] of order.entries()) {
    if (i && order[i - 1] === route) await new Promise((r) => setTimeout(r, 800));
    const left = a.deadline - Date.now();
    if (left < 1_000) break;
    try {
      const res = await fetch(`${route.base}/chat/completions`, {
        method: "POST",
        signal: AbortSignal.any([a.signal, AbortSignal.timeout(share(left, order, i))]),
        redirect: "error",
        headers: { "content-type": "application/json", authorization: `Bearer ${route.key}` },
        body: JSON.stringify({
          ...route.extra,
          model: route.model,
          max_tokens: Math.min(a.maxTokens, route.maxTokens),
          messages: [
            { role: "system", content: a.system },
            { role: "user", content: a.user },
          ],
        }),
      });
      if (!res.ok) {
        const r = refused(res, order, i);
        last = r.error;
        if (r.goOn) continue;
        const room = res.status === 429 && i < list.length + 1 ? await waitForRoom(list, a.deadline, a.signal) : undefined;
        if (room) {
          order.push(room);
          continue;
        }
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
      return { model: route.model, text, cut, inputTokens: count(body?.usage?.prompt_tokens), outputTokens: count(body?.usage?.completion_tokens) };
    } catch (e) {
      if (a.signal.aborted) throw new LiveError("cancelled");
      if (e instanceof LiveError) throw e;
      last = new LiveError(e instanceof Error && e.name === "TimeoutError" ? "timeout" : "model_failed");
    }
  }
  throw last;
}
