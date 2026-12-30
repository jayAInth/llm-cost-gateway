export const SIZES = ["small", "medium", "large"] as const;
export type Size = (typeof SIZES)[number];
export const LABEL: Record<Size, string> = { small: "Small", medium: "Medium", large: "Large" };

/** What the server sends for one model. `problem` replaces the text when there is no answer. */
export type Answer = {
  model: string;
  text: string;
  cut: boolean;
  inputTokens: number;
  outputTokens: number;
  /** Milliseconds from our request to the complete answer, in a live run only. Saved examples have none. */
  ms?: number;
  problem?: string;
};
export type Answers = Partial<Record<Size, Answer>>;

export const MAX_TASK = 4_000;
/** Includes the hidden reasoning some models do first. */
export const MAX_OUTPUT_TOKENS = 3_000;

/** "vendor/model-name" is shown as "model-name". */
export const shortModel = (id: string) => id.split("/").at(-1) || id;
