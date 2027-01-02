import re

MAX_FOUND = 5
# About 2,500 tokens: the local coder has 24,576 for everything.
MAX_ANSWER_CHARS = 8000
# In a long JSON answer: texts in a list, and texts of a single thing.
SHORT_TEXT = 200
LONG_TEXT = 4000
# What is kept of a thing inside another thing, like an issue's author.
NAMING_FIELDS = frozenset(
    {"id", "index", "number", "name", "login", "title", "label", "ref", "sha"}
)

WORD = re.compile(r"[A-Z]{2,}s\b|[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
# Words that say nothing about which action is meant.
FILLER = frozenset(
    (
        *(
            "a",
            "all",
            "an",
            "and",
            "by",
            "for",
            "from",
            "how",
            "i",
            "in",
            "is",
            "it",
            "its",
        ),
        *(
            "me",
            "my",
            "of",
            "on",
            "or",
            "that",
            "the",
            "this",
            "to",
            "what",
            "which",
            "with",
        ),
    )
)
# How people say it, and how services name it.
SAME_AS = {
    "fetch": ("get",),
    "pr": ("pull", "request"),
    "read": ("get",),
    "repo": ("repository",),
    "show": ("get",),
    "view": ("get",),
}
NAME_WEIGHT = 3.0
DESCRIPTION_WEIGHT = 2.0
ARGUMENT_WEIGHT = 0.5
# A read-only action wins over one that can't run yet when both match about as well.
RUNS_BONUS = 1.1
