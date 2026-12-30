export const MESSAGES = {
  not_configured: "Live answers are switched off right now. The saved examples still work.",
  limit_visitor: "You have used today's free requests. You can keep using the saved examples.",
  limit_global: "This demo has used all its free requests for today. The saved examples still work.",
  limit_unavailable: "Live answers are paused because the daily limit cannot be checked. Try again in a few minutes.",
  too_large: "That is more text than this demo can take. Shorten it and try again.",
  bad_input: "Something in the form needs a change. Check the marked field.",
  forbidden: "This request did not come from the app. Reload the page and try again.",
  model_busy: "The AI service is busy. Your text is still here. Try again in a minute.",
  model_failed: "The AI service did not answer. Your text is still here. Try again.",
  bad_answer: "The AI answer could not be read. This request was not counted. Try again.",
  timeout: "This took too long and was stopped. Try a shorter text.",
  cancelled: "Stopped.",
  internal: "Something went wrong on our side. Your text is still here. Try again.",
} as const;
export type Code = keyof typeof MESSAGES;
export class LiveError extends Error {
  constructor(
    readonly code: Code,
    /** Shown instead of the standard text. Must be written by us, never provider or user text. */
    readonly detail?: string,
    readonly field?: string,
  ) {
    super(detail ?? MESSAGES[code]);
  }
}
