"""Three tools for every connected service. Which services there are depends on who is asking."""

from dataclasses import dataclass
from typing import Any

from pydantic_ai import FunctionToolset, RunContext
from pydantic_ai.capabilities import AbstractCapability

from ...services.plugins.use import PluginAccess
from ..deps import AgentDeps

plugin_tools: FunctionToolset[AgentDeps] = FunctionToolset()


def _access(ctx: RunContext[AgentDeps]) -> PluginAccess:
    deps = ctx.deps
    return PluginAccess(deps.plugins, deps.allowed, deps.user.id)


@plugin_tools.tool
async def load_skill(ctx: RunContext[AgentDeps], plugin: str) -> str:
    """Read how to use a plugin well. Do this before you first use it in a chat.

    Args:
        plugin: A plugin's name from your instructions. If none are listed there, there are none.
    """
    return _access(ctx).load_skill(plugin)


@plugin_tools.tool
async def find_actions(ctx: RunContext[AgentDeps], plugin: str, what: str) -> str:
    """Search what a plugin can do. Returns the few best matches with the arguments they take.

    Args:
        plugin: A plugin's name from your instructions.
        what: A few words for what you want to do, like `list open issues`.
    """
    return await _access(ctx).find_actions(plugin, what)


# Any: each action takes different arguments, and the plugin checks them.
@plugin_tools.tool
async def call(
    ctx: RunContext[AgentDeps],
    plugin: str,
    action: str,
    args: dict[str, Any] | None = None,
) -> str:
    """Run one action of a plugin. A long answer is shortened, and says so.

    Args:
        plugin: A plugin's name from your instructions.
        action: The action's exact name, from find_actions or the plugin's skill.
        args: The action's arguments by name.
    """
    return await _access(ctx).call(plugin, action, args or {})


async def _instructions(ctx: RunContext[AgentDeps]) -> str | None:
    return _access(ctx).instructions()


@dataclass
class PluginTools(AbstractCapability[AgentDeps]):
    """Uses the services this person was given. Every agent has it."""

    def get_toolset(self) -> FunctionToolset[AgentDeps]:
        return plugin_tools

    def get_instructions(self):
        return _instructions
