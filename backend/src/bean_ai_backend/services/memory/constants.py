import re

# Also a CHECK in the database (models/memories.py).
MAX_MEMORY_LENGTH = 300
# All of a user's memories of one kind together. They are in every prompt, so this is what memory
# costs: about 500 tokens for facts about the user and 500 for facts about the work.
MAX_TOTAL_CHARS = 2_000
# Memories are in every prompt, so a memory that mentions one of these is refused, whoever wrote it.
# Too strict on purpose: losing "The user forgets passwords" is cheaper than keeping a password.
SECRET_WORDS = re.compile(
    r"\b(pass(word|code|phrase)s?|pins?|pin code|cvv|(api|access|secret|private|ssh)[ _-]?keys?"
    r"|(login|security|recovery|verification) codes?|(access|api|auth|bearer)[ _-]?tokens?"
    r"|credentials?|account numbers?|card numbers?)\b"
    r"|\b(sk|pk|ghp|gho|xox[a-z])[-_]\w{4,}",
    re.IGNORECASE,
)
# The reply is already on screen while this runs, but the next message has to wait for it.
LEARN_TIMEOUT_SECONDS = 10
# One person's facts are about 500 tokens, but the local model may be busy with chats.
TIDY_TIMEOUT_SECONDS = 120
# Both the schedule's id and the start of each run's workflow id.
TIDY_JOB_ID = "tidy-memories"
