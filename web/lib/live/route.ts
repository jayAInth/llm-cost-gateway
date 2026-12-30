import "server-only";
import type { z } from "zod";
import { LiveError } from "./errors";
import { llmReady } from "./llm";
import { type Quota, readQuota, takeQuota } from "./quota";

export type LiveEvent<T> =
  | { type: "quota"; quota: Quota }
  | { type: "step"; id: string; label: string; state: "active" | "done" | "skipped"; done?: number; total?: number }
  | { type: "part"; id: string; data: unknown }
  | { type: "result"; data: T }
  | { type: "error"; code: string; message: string; field?: string };
export type Step = (id: string, label: string, state?: "active" | "done" | "skipped", count?: { done: number; total: number }) => void;

const STATUS: Record<string, number> = { limit_visitor: 429, limit_global: 429, too_large: 413, bad_input: 400, forbidden: 403, not_configured: 503, limit_unavailable: 503 };
const headers = { "cache-control": "no-store", "x-content-type-options": "nosniff" };
const failure = (e: unknown) => {
  const x = e instanceof LiveError ? e : new LiveError("internal");
  if (!(e instanceof LiveError)) console.error("live route failed", e instanceof Error ? e.name : "unknown");
  return { type: "error" as const, code: x.code, message: x.message, ...(x.field ? { field: x.field } : {}) };
};

async function readBody(req: Request, max: number): Promise<unknown> {
  if (!req.headers.get("content-type")?.startsWith("application/json")) throw new LiveError("forbidden");
  const site = req.headers.get("sec-fetch-site");
  if (site && site !== "same-origin") throw new LiveError("forbidden");
  const chunks: Uint8Array[] = [];
  let size = 0;
  for await (const c of (req.body ?? []) as AsyncIterable<Uint8Array>) {
    if ((size += c.length) > max) throw new LiveError("too_large");
    chunks.push(c);
  }
  try {
    return JSON.parse(Buffer.concat(chunks).toString("utf8"));
  } catch {
    throw new LiveError("bad_input");
  }
}

/**
 * POST handler that streams one JSON event per line. Input is checked before a request is counted.
 * `charge: false` is only for follow-up steps that prove, with a sealed token, that their run was already counted.
 */
export function liveRoute<S extends z.ZodType, T>(o: {
  input: S;
  maxBytes?: number;
  charge?: boolean;
  run: (input: z.infer<S>, ctx: { step: Step; part: (id: string, data: unknown) => void; signal: AbortSignal; request: Request }) => Promise<T>;
}) {
  return async (request: Request): Promise<Response> => {
    let input: z.infer<S>;
    let quota: Awaited<ReturnType<typeof takeQuota>> | undefined;
    try {
      const parsed = o.input.safeParse(await readBody(request, o.maxBytes ?? 64_000));
      if (!parsed.success) {
        const i = parsed.error.issues[0];
        throw new LiveError("bad_input", i?.message, i?.path.join("."));
      }
      input = parsed.data;
      if (!llmReady()) throw new LiveError("not_configured");
      if (o.charge !== false) quota = await takeQuota(request.headers);
    } catch (e) {
      const f = failure(e);
      return Response.json(f, { status: STATUS[f.code] ?? 500, headers });
    }
    const stop = new AbortController();
    request.signal.addEventListener("abort", () => stop.abort(), { once: true });
    const enc = new TextEncoder();
    const stream = new ReadableStream<Uint8Array>({
      async start(out) {
        const send = (e: LiveEvent<T>) => {
          try {
            out.enqueue(enc.encode(`${JSON.stringify(e)}\n`));
          } catch {
            /* the reader has gone */
          }
        };
        // The host ends a request that stays silent for about 25 seconds, and a model can think longer. Readers skip empty lines.
        const beat = () => {
          try {
            out.enqueue(enc.encode("\n"));
          } catch {
            /* the reader has gone */
          }
        };
        beat();
        const alive = setInterval(beat, 5_000);
        if (quota) send({ type: "quota", quota: { limit: quota.limit, remaining: quota.remaining, resetsAt: quota.resetsAt } });
        try {
          const data = await o.run(input, {
            signal: stop.signal,
            request,
            step: (id, label, state = "active", count) => send({ type: "step", id, label, state, ...count }),
            part: (id, data) => send({ type: "part", id, data }),
          });
          send({ type: "result", data });
        } catch (e) {
          const f = failure(e);
          // Our or the provider's failure is not the visitor's cost. A cancelled run still used the model.
          if (quota && f.code !== "cancelled" && f.code !== "bad_input") {
            await quota.refund();
            send({ type: "quota", quota: { limit: quota.limit, remaining: Math.min(quota.limit, quota.remaining + 1), resetsAt: quota.resetsAt } });
          }
          send(f);
        }
        clearInterval(alive);
        try {
          out.close();
        } catch {
          /* already closed */
        }
      },
      cancel: () => stop.abort(),
    });
    return new Response(stream, { headers: { ...headers, "content-type": "application/x-ndjson; charset=utf-8", "x-accel-buffering": "no" } });
  };
}

/** GET handler: tells the page whether live answers work and how many are left. */
export async function liveStatus(request: Request): Promise<Response> {
  try {
    if (!llmReady()) throw new LiveError("not_configured");
    return Response.json({ live: true, quota: await readQuota(request.headers) }, { headers });
  } catch (e) {
    return Response.json({ live: false, message: failure(e).message }, { headers });
  }
}
