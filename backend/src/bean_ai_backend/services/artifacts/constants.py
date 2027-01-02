from datetime import timedelta

MAX_FILE_BYTES = 20 * 1024 * 1024
# Model providers refuse bigger images.
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_FILENAME_LENGTH = 200

# The first bytes of each file type a model can open. Anything else has to be text.
SIGNATURES = {
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
    b"GIF87a": "image/gif",
    b"GIF89a": "image/gif",
    b"%PDF-": "application/pdf",
}
TEXT = "text/plain"
PDF = "application/pdf"

# What files may cost in tokens. About 4 characters are one token; a local model has 32k in all.
# All of a message's files together, in the prompt. Anything longer is opened with read_attachment.
INLINE_CHARS = 16_000
# One read_attachment or search_attachment answer.
READ_CHARS = 8_000
# Shorter PDFs are sent as they are, so the model sees the layout and pictures too.
MAX_WHOLE_PDF_PAGES = 10
PREVIEW_CHARS = 500
# Longer lines are split, so one endless line can't fill an answer.
LINE_CHARS = 1_000
SEARCH_HITS = 30
SEARCH_LINE_CHARS = 240
# Splitting text into lines can't be interrupted, not even in a thread, so it's done this many
# characters at a time.
SPLIT_CHARS = 1_000_000

# A file that isn't attached to any message is deleted after this long.
UNUSED_FILE_AGE = timedelta(days=1)
