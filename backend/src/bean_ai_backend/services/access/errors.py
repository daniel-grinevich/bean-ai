class NotFound(LookupError):
    """No such person, group or connection. The message says which."""


class NotAllowed(Exception):
    """A change bean refuses, with why, for the admin who asked."""
