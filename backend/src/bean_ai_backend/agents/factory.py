from functools import cache
from typing import cast

from pydantic_ai import Agent
from pydantic_ai.agent.spec import get_capability_registry
from pydantic_ai.models import Model
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.models.openrouter import OpenRouterModel
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.providers.openrouter import OpenRouterProvider
from pydantic_ai.settings import ModelSettings

from ..core.config import agents, model_registry, settings
from .deps import AgentDeps
from .errors import AgentUnavailable
from .llms import KEY_ENV_VARS, ModelEntry
from .registry import load_instructions
from .tools import CAPABILITY_TYPES, EVERY_AGENT

# Checked at import, so a misspelled capability or an agent without instructions stops the server
# at startup.
agents.check_capabilities(get_capability_registry(CAPABILITY_TYPES))
INSTRUCTIONS = load_instructions(agents.agents)


class MissingApiKey(AgentUnavailable):
    pass


def is_available(entry: ModelEntry) -> bool:
    """Whether bean has the settings it needs to reach this model. Doesn't check that it's up."""
    if entry.provider == "vllm":
        return bool(settings.vllm_url)
    return bool(settings.api_key(entry.provider))


def build_model(entry: ModelEntry) -> Model:
    model_settings = cast(ModelSettings, entry.settings)
    if entry.provider == "vllm":
        if not settings.vllm_url:
            raise AgentUnavailable(
                f"VLLM_URL is not set, so Bean can't reach {entry.label}."
            )
        return OpenAIChatModel(
            entry.model,
            # vLLM has no key, but the OpenAI client refuses to start without one.
            provider=OpenAIProvider(
                base_url=f"{settings.vllm_url.rstrip('/')}/v1", api_key="not-needed"
            ),
            settings=model_settings,
        )
    key = settings.api_key(entry.provider)
    if not key:
        raise MissingApiKey(
            f"{KEY_ENV_VARS[entry.provider]} is not set, so Bean can't reach {entry.label}."
        )
    if entry.provider == "anthropic":
        return AnthropicModel(
            entry.model,
            provider=AnthropicProvider(api_key=key),
            settings=model_settings,
        )
    return OpenRouterModel(
        entry.model,
        provider=OpenRouterProvider(api_key=key, app_title="Bean AI"),
        settings=model_settings,
    )


# One Agent per (agent, model) pair, built on first use so the server can start (and /api/health works)
# without keys. A missing key raises before caching, so fixing the setting and restarting is all it takes.
# Agents are shared by every chat; what differs per run (the repository) comes in as AgentDeps.
@cache
def get_agent(agent_id: str, model_id: str) -> Agent[AgentDeps, str]:
    agent_entry = agents.get(agent_id)
    if agent_entry is None:
        raise KeyError(agent_id)

    model_entry = model_registry.get(model_id)
    if model_entry is None:
        raise KeyError(model_id)

    model = build_model(model_entry)
    agent = Agent.from_spec(
        agent_entry,
        model=model,
        name=agent_id,
        instructions=INSTRUCTIONS[agent_id],
        deps_type=AgentDeps,
        custom_capability_types=CAPABILITY_TYPES,
        capabilities=EVERY_AGENT,
    )
    return cast(Agent[AgentDeps, str], agent)
