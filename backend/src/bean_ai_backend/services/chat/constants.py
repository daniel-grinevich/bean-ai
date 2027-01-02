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

# What one turn may hold, as parts of a model's room for the prompt (services/chat/budget.py). On the
# local coder, with 16,384 tokens of room: summarize at 13,100, down to 6,100, 800 for summaries,
# and 8,200 characters for one tool result.
SUMMARIZE_AT = 0.8
SUMMARIZE_DOWN_TO = 0.375
SUMMARIES_SHARE = 0.05
RESULT_SHARE = 0.125
# How many results of that size one turn may open again.
OPENED_RESULTS = 2
# The biggest a single result gets, however big the model. Also what read_file reads at most.
MAX_RESULT_CHARS = 100_000

# Estimating tokens (services/chat/tokens.py).
CHARS_PER_TOKEN = 4
BYTES_PER_TOKEN = 3.5
PART_TOKENS = 8
IMAGE_TOKENS = 1_600
# A PDF that is sent whole has at most 10 pages (artifacts/constants.py).
PDF_TOKENS = 30_000

# Saved tool results.
RESULT_PREVIEW_CHARS = 800
# About what the line above a preview takes.
LABEL_TOKENS = 100
MAX_SAVED_CHARS = 2_000_000
# What a tool that limits its own answer may add to it, like "Lines 1 to 80 of 900".
RESULT_SLACK_CHARS = 500
# Less room than this isn't worth opening something for. Above one line (artifacts LINE_CHARS).
MIN_OPEN_CHARS = 1_200
# How many messages open_messages looks at; its characters run out long before.
MAX_OPENED_MESSAGES = 200

# Also a CHECK in the database (models/thread.py). About 500 tokens.
MAX_NOTE_CHARS = 2_000

# Summaries. Their lengths are also CHECKs in the database, with room for the numbers of the results.
MIN_SUMMARY_CHARS = 1_200
MAX_SUMMARY_CHARS = 4_000
MAX_HEADLINE_CHARS = 160
MAX_RESULTS_NAMED = 10
# The most one summary covers.
MAX_SUMMARIZED_TOKENS = 60_000
# How much of each tool call and result the summarizer reads.
SUMMARIZED_CALL_CHARS = 200
SUMMARIZED_RESULT_CHARS = 500
# The reply is already on screen while this runs, but the next message has to wait for it. What isn't
# done by then is done after the next reply.
SUMMARIZE_TIMEOUT_SECONDS = 45

# Excerpts of summarized messages that go with the user's new message (services/chat/excerpts.py). About
# 500 tokens.
EXCERPTS = 6
EXCERPT_CHARS = 1_800
PIECE_CHARS = 300
STEM_CHARS = 6
