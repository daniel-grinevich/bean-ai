class AgentUnavailable(RuntimeError):
    """The agent can't run: an API key isn't configured, or the run lacks what it needs (a repository).

    The message is shown to the user as-is, so say what's missing and how to fix it.
    """


class PromptTooLong(RuntimeError):
    """The user's message and what goes with it don't fit in the model, even without older messages."""
