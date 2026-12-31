from fastapi import APIRouter

from ..agents.factory import is_available
from ..core.config import agents, model_registry
from ..core.connections import ConnectionsDep
from ..schemas.agents import AgentInfo, AgentList, ModelInfo, ModelList
from ..services.chat.local_models import gpus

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
async def list_models(connections: ConnectionsDep) -> ModelList:
    running = (await gpus(connections.vllm)).running
    return ModelList(
        default=model_registry.default,
        models=[
            ModelInfo(
                id=m.id,
                label=m.label,
                provider=m.provider,
                available=(
                    m.id == running if m.provider == "vllm" else is_available(m)
                ),
            )
            for m in model_registry.enabled()
        ],
    )
