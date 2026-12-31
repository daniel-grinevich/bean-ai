from pydantic import BaseModel

from ..agents.llms import Provider


class AgentInfo(BaseModel):
    id: str
    # What the agent is for, from agents.yaml; for people picking an agent.
    description: str | None


class AgentList(BaseModel):
    default: str
    agents: list[AgentInfo]


class ModelInfo(BaseModel):
    id: str
    label: str
    provider: Provider
    # Cloud: whether the server has the provider's API key. Local: whether the GPUs run it now.
    available: bool


class ModelList(BaseModel):
    default: str
    models: list[ModelInfo]
