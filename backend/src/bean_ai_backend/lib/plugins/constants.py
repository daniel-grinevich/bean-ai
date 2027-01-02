from pathlib import Path

# Relative to the working directory, like models.yaml: backend/ locally, /app in the image.
PLUGINS_DIR = Path("plugins")

TIMEOUT_SECONDS = 15.0
# For one whole action, redirects included.
CALL_SECONDS = 30.0
# The service's list of actions is fetched again after this long.
LIST_MAX_AGE_SECONDS = 3600.0
# Forgejo's list is 0.9 MB.
MAX_LIST_BYTES = 10_000_000
# More of an answer than this is never read.
MAX_ANSWER_BYTES = 2_000_000
MAX_REDIRECTS = 3
MAX_ERROR_CHARS = 300
MAX_DESCRIPTION_CHARS = 200
MAX_ENUM_VALUES = 12
