import "server-only";
import { z } from "zod";
import { askText } from "./ask-text";
import { SYSTEM } from "./instruction";
import { LiveError } from "./live/errors";
import { modelFor } from "./live/llm";
import type { Step } from "./live/route";
import { type Answer, LABEL, MAX_OUTPUT_TOKENS, MAX_TASK, SIZES, type Size } from "./sizes";

// The page cannot change these, nor the instruction or the models.
const MAX_SECONDS = 54; // the hosting service ends a request after 60

export const input = z.strictObject({
  task: z
    .string()
    .trim()
    .min(1, "Paste a task first.")
    .max(MAX_TASK, `This task is too long. The limit is ${MAX_TASK.toLocaleString("en-US")} characters.`),
  /** Which of the three fixed models to ask. The caller can leave one out, never name a model. */
  sizes: z
    .array(z.enum(SIZES))
    .min(2, "Compare at least two models.")
    .max(SIZES.length)
    .refine((s) => new Set(s).size === s.length, "Each model can be asked once.")
    .optional(),
});

/** The three models, or undefined when they are not three different ones: then there is nothing to compare. */
export function threeModels(): Record<Size, string> | undefined {
  const own = SIZES.map((s) => [s, modelFor(s)] as const);
  if (own.some(([, m]) => !m) || new Set(own.map(([, m]) => m)).size < SIZES.length) return undefined;
  return Object.fromEntries(own) as Record<Size, string>;
}

const PROBLEM: Partial<Record<string, string>> = {
  model_busy: "This model is busy. Try again in a minute.",
  timeout: "This model took too long and was stopped.",
};

type Context = { step: Step; part: (id: string, data: unknown) => void; signal: AbortSignal };

/** One counted run: the same task to two or three models, each answer sent on as soon as it is ready. */
export async function compare({ task, sizes }: z.infer<typeof input>, { step, part, signal }: Context) {
  const models = threeModels();
  if (!models) throw new LiveError("not_configured");
  const parallel = Math.min(3, Math.max(1, Math.trunc(Number(process.env.LLM_PARALLEL ?? 3)) || 3));
  const deadline = Date.now() + MAX_SECONDS * 1_000;
  const waiting = SIZES.filter((s) => !sizes || sizes.includes(s));
  let done = 0;
  let last: LiveError | undefined;

  const worker = async () => {
    for (let size = waiting.shift(); size; size = waiting.shift()) {
      if (signal.aborted) throw new LiveError("cancelled");
      const model = models[size];
      step(size, LABEL[size]);
      const start = performance.now();
      try {
        const a = await askText({ model, system: SYSTEM, user: task, maxTokens: MAX_OUTPUT_TOKENS, deadline, signal });
        if (a.text) done++;
        part(size, { model, ...a, ms: Math.round(performance.now() - start), ...(a.text ? {} : { problem: "This model reached our length limit before it wrote an answer." }) } satisfies Answer);
      } catch (e) {
        if (!(e instanceof LiveError) || e.code === "cancelled") throw e;
        last = e;
        const problem = PROBLEM[e.code] ?? "This model did not answer.";
        part(size, { model, text: "", cut: false, inputTokens: 0, outputTokens: 0, problem } satisfies Answer);
      }
      step(size, LABEL[size], "done");
    }
  };
  await Promise.all(Array.from({ length: parallel }, worker));
  if (!done) throw last ?? new LiveError("model_failed"); // refunds the run
  return { answered: done };
}
