"""OpenRouter headline USD per million tokens, 2026-12-25."""
from typing import NamedTuple


class Candidate(NamedTuple):
    model: str
    input_rate: float
    output_rate: float
    weights: str | None = None  # Verified public Hugging Face repository


CATALOG = {
    "@qwen": Candidate("qwen/qwen3.5-flash-02-23", .065, .26),
    "@luna": Candidate("openai/gpt-6-luna", .10, .50),
    "@haiku": Candidate("anthropic/claude-haiku-5.5", .10, .50),
    "@mistral": Candidate("mistralai/mistral-small-2603", .15, .60, "mistralai/Mistral-Small-4-119B-2603"),
    "@glm": Candidate("z-ai/glm-5.3-flash", .075, .25, "zai-org/GLM-5.3-Flash"),
    "@deepseek": Candidate("deepseek/deepseek-v4.1-flash-1214", .02, .10, "deepseek-ai/DeepSeek-V4.1-Flash-1214"),
    "@oss120b": Candidate("openai/gpt-oss-120b", .09, .36, "openai/gpt-oss-120b"),
    "@oss20b": Candidate("openai/gpt-oss-20b", .03, .13, "openai/gpt-oss-20b"),
    "@gemini": Candidate("google/gemini-3.5-flash-lite", .30, 2.50),
}
