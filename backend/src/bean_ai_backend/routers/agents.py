from fastapi import APIRouter

from ..core.config import agents, model_registry, settings
from ..schemas.agents import AgentInfo, AgentList, ModelInfo, ModelList

router = APIRouter()


@router.get("/agents")
async def list_agents() -> AgentList:
    return AgentList(
        default=agents.default,
        agents=[
            AgentInfo(
                id=agent_id,
                description=str(entry.description) if entry.description else None,
            )
            for agent_id, entry in agents.agents.items()
        ],
    )


@router.get("/models")
async def list_models() -> ModelList:
    return ModelList(
        default=model_registry.default,
        models=[
            ModelInfo(
                id=m.id,
                label=m.label,
                provider=m.provider,
                available=bool(settings.api_key(m.provider)),
            )
            for m in model_registry.enabled()
        ],
    )
