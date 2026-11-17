import Anthropic from "@anthropic-ai/sdk";

/** Every model call names its step here so each can move to a cheaper model on its own. */
const MODEL_ENV = {
  research: "REFRAME_RESEARCH_MODEL",
  extract: "REFRAME_EXTRACT_MODEL",
  signals: "REFRAME_SIGNALS_MODEL",
  reel: "REFRAME_REEL_MODEL",
  summary: "REFRAME_SUMMARY_MODEL",
} as const;
export type Step = keyof typeof MODEL_ENV;

export function modelFor(step: Step): string {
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

/** True if some Claude API credential is configured, so the server can say so instead of failing per reel. */
export function hasCredentials(): boolean {
  const env = process.env;
  return Boolean(env.REFRAME_ANTHROPIC_API_KEY || env.ANTHROPIC_API_KEY || env.ANTHROPIC_AUTH_TOKEN);
}

export interface UsageTotals {
  calls: number;
  input_tokens: number;
  output_tokens: number;
}

const usageByStep = new Map<string, UsageTotals>();

/** Tally tokens per step and model, so the cost of each step is visible before choosing cheaper models. */
export function recordUsage(step: Step, model: string, usage: { input_tokens: number; output_tokens: number }): void {
  const key = `${step} (${model})`;
  const totals = usageByStep.get(key) ?? { calls: 0, input_tokens: 0, output_tokens: 0 };
  totals.calls += 1;
  totals.input_tokens += usage.input_tokens;
  totals.output_tokens += usage.output_tokens;
  usageByStep.set(key, totals);
}

export function usageReport(): Record<string, UsageTotals> {
  return Object.fromEntries(usageByStep);
}
