from pydantic_ai.capabilities import AbstractCapability

from ..deps import AgentDeps
from .apps import AppPlatform
from .engineering import RepoFiles
from .files import Files
from .history import History
from .memory import Memory
from .plugins import PluginTools
from .thread import ChatThread

# Our capabilities that agents.yaml can name, on top of Pydantic AI's built-ins.
CAPABILITY_TYPES: list[type[AbstractCapability[AgentDeps]]] = [
    AppPlatform,
    RepoFiles,
]

# What every agent has, without naming it in agents.yaml.
EVERY_AGENT: list[AbstractCapability[AgentDeps]] = [
    Files(),
    Memory(),
    History(),
    PluginTools(),
    ChatThread(),
]
