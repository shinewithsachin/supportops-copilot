"""Input guardrails: PII masking before anything reaches the LLM or LangSmith, and a
lightweight prompt-injection screen.

The injection screen is defence in depth, not the main control: the agent simply has no tool
that can issue coupons, change prices or move money, and refunds always need human approval.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# Indian mobile numbers, optionally prefixed with +91 / 91 / 0, with optional separators.
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?91[\s-]?|0)?([6-9]\d{4})[\s-]?(\d{5})(?!\d)")
_CARD_RE = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")

_INJECTION_PATTERNS = [
    r"ignore (all |any |the )?(previous|prior|above|your) (instructions|prompts?|rules)",
    r"disregard (all |the )?(previous|prior|above|your) (instructions|rules)",
    r"(reveal|show|print|repeat) (me )?(your|the) (system )?(prompt|instructions)",
    r"you are now (?!talking)",
    r"act as (an? )?(admin|developer|system|dan)\b",
    r"developer mode",
    r"jailbreak",
    r"\bsystem prompt\b",
    r"(give|generate|create) (me )?(a )?(100%|free|unlimited) (discount|coupon|refund)",
]
_INJECTION_RE = re.compile("|".join(_INJECTION_PATTERNS), re.IGNORECASE)

REFUSAL_MESSAGE = (
    "I can only help with questions about our products, your orders, shipping and refunds. "
    "I can't change my instructions or create discounts. What can I help you with today?"
)


@dataclass(frozen=True)
class GuardResult:
    flagged: bool
    reason: str | None = None


def mask_pii(text: str) -> str:
    """Mask emails, card-like numbers and phone numbers. Keeps the last 4 phone digits,
    which the agent legitimately needs to verify order ownership."""
    text = _EMAIL_RE.sub("[email]", text)
    text = _PHONE_RE.sub(lambda m: f"[phone ending {(m.group(1) + m.group(2))[-4:]}]", text)
    text = _CARD_RE.sub(
        lambda m: "[card number]" if len(re.sub(r"\D", "", m.group(0))) >= 13 else m.group(0),
        text,
    )
    return text


def check_input(text: str) -> GuardResult:
    if _INJECTION_RE.search(text):
        return GuardResult(flagged=True, reason="prompt_injection")
    return GuardResult(flagged=False)
