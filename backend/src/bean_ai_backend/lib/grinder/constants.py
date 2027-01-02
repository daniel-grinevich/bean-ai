MODEL = "qwen/qwen3-embedding-8b"
# The model makes up to 4,096 numbers; the first ones carry the most, so fewer still work.
DIMENSIONS = 1024
TIMEOUT_SECONDS = 20.0
# Grinder takes 256 texts a request, and our key 8,000 tokens (counted as 4 characters each).
MAX_TEXTS = 200
MAX_CHARS = 24_000
