"""Deterministic checks on facts and saved runs. Fact matching is shared with scripts/check_content.py."""
import re

# === Part 1: fact matching (phase 3) ===========================================

CURRENCY = re.compile(r"[$€£]")
THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
WHITESPACE = re.compile(r"\s+")


def normalise(text: str) -> str:
    """Answers text in matching form: lowercase, single spaces, no currency symbols, no thousands commas."""
    text = THOUSANDS.sub("", CURRENCY.sub("", text.lower()))
    return WHITESPACE.sub(" ", text).strip()


def match_pattern(pattern: str, text: str) -> bool:
    """Answers whether a pattern occurs in text; a "re:" pattern is a regex run on the normalised text."""
    if pattern.startswith("re:"):
        return re.search(pattern[3:], normalise(text), re.IGNORECASE) is not None
    return normalise(pattern) in normalise(text)


def match_fact(fact: dict, text: str) -> bool:
    """Answers whether any of a fact's patterns occurs in text."""
    return any(match_pattern(p, text) for p in fact["patterns"])


# === Part 2: run-level measures (phase 8 appends below this line) ===============
