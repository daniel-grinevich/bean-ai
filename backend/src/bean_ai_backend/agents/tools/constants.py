# What a tool can say about itself, as its `metadata`. agents/tools/thread.py reads it. A tool without
# any is treated safely: long answers are saved, and the same call isn't run twice in one turn.

# It can be asked for the same text again, in parts, so a long answer is cut instead of saved.
REFETCHABLE = {"refetchable": True}
# The same call can have a new answer within one turn.
REPEATABLE = {"repeatable": True}
