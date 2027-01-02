"""How much of a model's context one turn may use."""

from dataclasses import dataclass
from typing import Self

from ...agents.llms import ModelEntry
from .constants import (
    CHARS_PER_TOKEN,
    MAX_RESULT_CHARS,
    MAX_SUMMARIZED_TOKENS,
    MAX_SUMMARY_CHARS,
    MIN_SUMMARY_CHARS,
    OPENED_RESULTS,
    RESULT_SHARE,
    SUMMARIES_SHARE,
    SUMMARIZE_AT,
    SUMMARIZE_DOWN_TO,
)


@dataclass(frozen=True)
class Budget:
    # Tokens for the prompt: everything but the reply.
    room: int

    @classmethod
    def for_model(cls, entry: ModelEntry) -> Self:
        half = entry.context_tokens // 2
        reply = entry.settings.get("max_tokens")
        # Never more than half for the reply, or a wrong max_tokens would leave no prompt.
        return cls(
            entry.context_tokens - min(reply if isinstance(reply, int) else half, half)
        )

    @property
    def summarize_at(self) -> int:
        return int(self.room * SUMMARIZE_AT)

    @property
    def summarize_down_to(self) -> int:
        return int(self.room * SUMMARIZE_DOWN_TO)

    @property
    def summaries(self) -> int:
        return int(self.room * SUMMARIES_SHARE)

    @property
    def summary_chars(self) -> int:
        return min(MAX_SUMMARY_CHARS, max(MIN_SUMMARY_CHARS, self.summaries))

    @property
    def summarized_at_once(self) -> int:
        """Tokens of chat that one summary covers; the other half is room for a wrong estimate."""
        return min(MAX_SUMMARIZED_TOKENS, self.room // 2)

    @property
    def result_chars(self) -> int:
        return min(MAX_RESULT_CHARS, int(self.room * RESULT_SHARE) * CHARS_PER_TOKEN)

    @property
    def open_chars(self) -> int:
        return self.result_chars * OPENED_RESULTS
