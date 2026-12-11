"""Number verifier: every number in a report must exist in the computed facts.

Pandas computes the statistics; the report writer (a template or an LLM) only
phrases them. This module is the safety net that catches an invented figure.
Names, dates and sentences stored in the facts are removed from the text first,
so a player called "kiro7" or a date like 2026-03-14 is not mistaken for a statistic.
"""
import re
from dataclasses import dataclass, field

ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?")
LIST_MARKER = re.compile(r"(?m)^\s*\d+[.)]\s+")


@dataclass
class VerifyResult:
    checked: int = 0
    unverified: list = field(default_factory=list)

    @property
    def ok(self):
        return not self.unverified


def collect_numbers(obj, found=None):
    """All int/float values anywhere inside nested dicts and lists (booleans excluded)."""
    found = [] if found is None else found
    if isinstance(obj, bool):
        return found
    if isinstance(obj, (int, float)):
        found.append(float(obj))
    elif isinstance(obj, dict):
        for value in obj.values():
            collect_numbers(value, found)
    elif isinstance(obj, (list, tuple)):
        for value in obj:
            collect_numbers(value, found)
    return found


def collect_strings(obj, found=None):
    found = [] if found is None else found
    if isinstance(obj, str):
        found.append(obj)
    elif isinstance(obj, dict):
        for value in obj.values():
            collect_strings(value, found)
    elif isinstance(obj, (list, tuple)):
        for value in obj:
            collect_strings(value, found)
    return found


def _matches(token, allowed):
    """True if `token` equals an allowed value after rounding to the token's own decimals."""
    value = abs(float(token))
    decimals = len(token.split(".")[1]) if "." in token else 0
    return any(abs(round(abs(a), decimals) - value) < 1e-9 for a in allowed)


def verify_numbers(text, facts):
    """Check every numeric token in `text` against the numbers in `facts`."""
    allowed = collect_numbers(facts)
    cleaned = text
    for s in sorted({s for s in collect_strings(facts) if len(s) >= 3}, key=len, reverse=True):
        cleaned = cleaned.replace(s, " ")
    cleaned = ISO_DATE.sub(" ", cleaned)
    cleaned = LIST_MARKER.sub("", cleaned)

    result = VerifyResult()
    for token in NUMBER.findall(cleaned):
        result.checked += 1
        if not _matches(token, allowed) and token not in result.unverified:
            result.unverified.append(token)
    return result
