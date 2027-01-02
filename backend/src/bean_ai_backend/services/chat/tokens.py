"""Roughly how many tokens something is, without the model's own tokenizer.

Measured against Qwen3 Coder's tokenizer on 2027-01-01, as estimate / real:
- 1.04 to 1.43 for English, code and JSON, German, Russian and Chinese: a bit early is fine.
- 0.77 to 0.96 for text full of ids, dates and numbers, and 0.54 for random letters, like base64.
So it can be up to half too low. `last_measured` makes up for that with what the model itself counted
for the last reply.
"""

import json
import math
from collections.abc import Iterable, Sequence

from pydantic_ai.messages import (
    BinaryContent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ThinkingPart,
    ToolCallPart,
    ToolReturnPart,
    UserContent,
    UserPromptPart,
)
from pydantic_ai.models import ModelRequestParameters

from ..artifacts.constants import PDF
from .constants import BYTES_PER_TOKEN, IMAGE_TOKENS, PART_TOKENS, PDF_TOKENS

# In a response's metadata: what we had estimated for its prompt, and the part of that which isn't
# messages (instructions and tools).
ESTIMATE, OVERHEAD = "bean_estimate", "bean_overhead"


def text_tokens(text: str) -> int:
    # Qwen counts every digit as a token.
    digits = sum(text.count(d) for d in "0123456789")
    size = len(text.encode("utf-8", "replace"))
    return math.ceil(digits + (size - digits) / BYTES_PER_TOKEN)


def _content_tokens(content: str | Sequence[UserContent]) -> int:
    if isinstance(content, str):
        return text_tokens(content)
    total = 0
    for item in content:
        if isinstance(item, str):
            total += text_tokens(item)
        elif isinstance(item, BinaryContent):
            total += PDF_TOKENS if item.media_type == PDF else IMAGE_TOKENS
    return total


def message_tokens(messages: Iterable[ModelMessage]) -> int:
    total = 0
    for message in messages:
        for part in message.parts:
            total += PART_TOKENS
            if isinstance(part, UserPromptPart):
                total += _content_tokens(part.content)
            elif isinstance(part, ToolReturnPart):
                total += text_tokens(part.model_response_str())
            elif isinstance(part, ToolCallPart):
                total += text_tokens(part.tool_name + part.args_as_json_str())
            elif isinstance(part, TextPart | ThinkingPart):
                total += text_tokens(part.content)
            else:
                # Retries and the like: how they are written to the prompt is up to the provider.
                total += text_tokens(str(getattr(part, "content", "")))
    return total


def overhead_tokens(parameters: ModelRequestParameters) -> int:
    """The instructions and the tools."""
    instructions = sum(
        text_tokens(p.content) for p in parameters.instruction_parts or []
    )
    tools = sum(
        PART_TOKENS
        + text_tokens(
            f"{t.name}{t.description or ''}{json.dumps(t.parameters_json_schema)}"
        )
        for t in parameters.function_tools
    )
    return instructions + tools


def last_measured(history: Sequence[ModelMessage]) -> tuple[float, int]:
    """From the last reply: how many times too low our estimate was, at least 1, and the overhead."""
    for message in reversed(history):
        if isinstance(message, ModelRequest) or not message.metadata:
            continue
        estimate = message.metadata.get(ESTIMATE)
        overhead = message.metadata.get(OVERHEAD)
        if isinstance(estimate, int) and isinstance(overhead, int) and estimate > 0:
            return max(1.0, message.usage.input_tokens / estimate), overhead
    return 1.0, 0


def remember_estimate(response: ModelResponse, estimate: int, overhead: int) -> None:
    response.metadata = {
        **(response.metadata or {}),
        ESTIMATE: estimate,
        OVERHEAD: overhead,
    }
