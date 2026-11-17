import Anthropic from "@anthropic-ai/sdk";

/** Every model call names its step here so each can move to a cheaper model on its own. */
const MODEL_ENV = {
  research: "REFRAME_RESEARCH_MODEL",
  extract: "REFRAME_EXTRACT_MODEL",
  signals: "REFRAME_SIGNALS_MODEL",
} as const;

export function modelFor(step: keyof typeof MODEL_ENV): string {
  return process.env[MODEL_ENV[step]] ?? "claude-opus-5-5";
}

/**
 * REFRAME_ANTHROPIC_API_KEY lets the key live beside other tools that read ANTHROPIC_API_KEY
 * for themselves; when it is unset the SDK falls back to its usual credential lookup.
 */
export function makeClient(): Anthropic {
  return new Anthropic({ apiKey: process.env.REFRAME_ANTHROPIC_API_KEY });
}

/**
 * If the model declines a request, the API retries it on a fallback model in the same call.
 * Haiku models have no server-side fallback, so the option is left off for them.
 */
export function fallbackParams(model: string) {
  if (model.startsWith("claude-haiku")) return {};
  return { betas: ["server-side-fallback-2026-07-01"], fallbacks: "default" as const };
}

/** A one-line message for a failed run, for the command-line tools. */
export function describeError(error: unknown): string {
  if (error instanceof Anthropic.AuthenticationError) {
    return "The Claude API rejected the credentials. Set ANTHROPIC_API_KEY and try again.";
  }
  if (error instanceof Anthropic.RateLimitError) return "Rate limited by the Claude API. Wait a moment and try again.";
  if (error instanceof Anthropic.APIError) return `Claude API error ${error.status}: ${error.message}`;
  return error instanceof Error ? error.message : String(error);
}
