from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from ..core.config import agents, model_registry


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    conversation_id: UUID | None = None
    model: str | None = None
    agent: str | None = None
    # Ids from POST /api/attachments.
    attachment_ids: list[UUID] = Field(default=[], max_length=10)

    @field_validator("model")
    @classmethod
    def _known_model(cls, value: str | None) -> str | None:
        if value is not None and model_registry.get(value) is None:
            raise ValueError(f"Unknown model {value!r}; see /api/models")
        return value

    @field_validator("agent")
    @classmethod
    def _known_agent(cls, value: str | None) -> str | None:
        if value is not None and agents.get(value) is None:
            raise ValueError(f"Unknown agent {value!r}; see /api/agents")
        return value
