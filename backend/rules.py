"""Shadow signals only: these rules never publish, hide or open a review case."""

import re
import unicodedata

RULE_VERSION = "shadow-rules-v1"
PATTERNS = {
    "direct_threat": re.compile(
        r"\b(?:i will|i'll|we will|we'll|i am going to|i'm going to)\s+"
        r"(?:kill|shoot|hurt|stab)\s+(?:you|him|her|them)\b"
    ),
    "obfuscated_insult": re.compile(r"\bi[\W_]+d[\W_]*i[\W_]*o[\W_]*t\b"),
}


def observe_rules(text):
    normalized = unicodedata.normalize("NFKC", text).lower().replace("’", "'")
    normalized = re.sub("[\u200b-\u200d\ufeff]", "", normalized)
    matches = []
    for rule_id, pattern in PATTERNS.items():
        for match in pattern.finditer(normalized):
            prefix = normalized[max(0, match.start() - 60) : match.start()]
            # Quotes, attribution and negation are ambiguous; report them separately.
            ambiguous = (
                normalized[: match.start()].count('"') % 2 == 1
                or normalized.lstrip().startswith(">")
                or bool(re.search(r"\b(?:not|never|don't|do not|said|wrote|quote)\b", prefix))
            )
            matches.append({"rule_id": rule_id, "ambiguous_context": ambiguous})
    return {
        "version": RULE_VERSION,
        "matches": matches,
        "would_hold": any(not match["ambiguous_context"] for match in matches),
    }
