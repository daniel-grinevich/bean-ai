SEARCH_RESULTS = 20
# Characters of a message to show with a search result, and how many of them before the match.
SNIPPET_LENGTH = 160
SNIPPET_BEFORE = 40

# Searching by meaning. A result is at most one piece, so an answer is about 1,500 tokens.
CHUNK_LENGTH = 1_200
CHUNK_OVERLAP = 200
RECALL_RESULTS = 5
# What one search embeds first. The rest waits for the next search.
EMBED_MESSAGES_PER_SEARCH = 200
EMBED_CHARS_PER_SEARCH = 70_000
