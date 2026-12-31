# Also a CHECK in the database (models/memories.py).
MAX_MEMORY_LENGTH = 300
# All of a user's memories of one kind together. They are in every prompt, so this is what memory
# costs: about 500 tokens for facts about the user and 500 for facts about the work.
MAX_TOTAL_CHARS = 2_000
