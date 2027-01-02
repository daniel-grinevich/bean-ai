import math
from collections import Counter
from collections.abc import Collection

from ...lib.plugins import Action
from .constants import (
    ARGUMENT_WEIGHT,
    DESCRIPTION_WEIGHT,
    FILLER,
    NAME_WEIGHT,
    RUNS_BONUS,
    SAME_AS,
    WORD,
)


def words(text: str) -> set[str]:
    """Lowercase words without their endings, with camelCase split."""
    found: set[str] = set()
    for word in (_stem(w.lower()) for w in WORD.findall(text)):
        if word not in FILLER:
            found.update(_stem(w) for w in SAME_AS.get(word, (word,)))
    return found


def _stem(word: str) -> str:
    """Rough, but the same on both sides: changes, changed and changing are all chang."""
    if len(word) > 4 and word.endswith("ies"):
        return f"{word[:-3]}y"
    for ending in ("ing", "ed", "es", "s", "e"):
        if len(word) - len(ending) >= 3 and word.endswith(ending):
            return word if word.endswith("ss") else word.removesuffix(ending)
    return word.removesuffix("s") if word == "prs" else word


def best(
    actions: list[Action], what: str, runs: Collection[str], limit: int
) -> list[Action]:
    """The actions that share the most words with `what`. Rare words count for more."""
    wanted = words(what)
    weights: list[dict[str, float]] = []
    for action in actions:
        weight = dict.fromkeys(
            words(" ".join(a.name for a in action.arguments)), ARGUMENT_WEIGHT
        )
        weight |= dict.fromkeys(words(action.description), DESCRIPTION_WEIGHT)
        weight |= dict.fromkeys(words(action.name), NAME_WEIGHT)
        weights.append(weight)
    seen_in = Counter(word for weight in weights for word in weight)
    scored: list[tuple[float, int, Action]] = []
    for action, weight in zip(actions, weights, strict=True):
        score = sum(
            weight[word] * math.log(1 + len(actions) / seen_in[word])
            for word in wanted & weight.keys()
        )
        if score:
            score *= RUNS_BONUS if action.name in runs else 1
            # issueCreateIssue before issueCreateLabel, when a label wasn't asked for.
            name = words(action.name)
            score *= 1 + len(name & wanted) / max(len(name), 1)
            # On a tie, the action with fewer words is the more general one.
            scored.append((-score, len(weight), action))
    scored.sort(key=lambda s: s[:2])
    return [action for _, _, action in scored[:limit]]
