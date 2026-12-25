"""OpenRouter headline USD per million tokens, 2026-12-25."""
from typing import NamedTuple


class Candidate(NamedTuple):
    model: str
    input_rate: float
    output_rate: float


CATALOG = {
    "@qwen": Candidate("qwen/qwen3.5-flash-02-23", .065, .26),
    "@luna": Candidate("openai/gpt-6-luna", .10, .50),
    "@haiku": Candidate("anthropic/claude-haiku-5.5", .10, .50),
    "@mistral": Candidate("mistralai/mistral-small-2603", .15, .60),
    "@glm": Candidate("z-ai/glm-5.3-flash", .075, .25),
    "@deepseek": Candidate("deepseek/deepseek-v4.1-flash-1214", .013, .21),
}
