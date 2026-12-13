"""Enterprise security guardrails for ResolveIQ.

Covers three key viva/exam topics:
1. PII Redaction: Scrubs emails, phones, employee IDs, credit cards, API keys,
   and inline passwords BEFORE sending text to any LLM or saving to SQLite logs.
2. Prompt-Injection Defence: Treats retrieved KB chunks and web snippets as
   UNTRUSTED DATA. Strips instruction-like lines and detects override attempts
   so a poisoned document can never hijack tool execution.
3. Safe Error Messages: Prevents leaking secrets or stack traces to clients.
"""

from __future__ import annotations

import re
from typing import Tuple, List

# ---------------------------------------------------------------------------
# 1. PII Redaction Patterns
# ---------------------------------------------------------------------------
# Ordered from most specific (API keys/cards) to general (phones/emails).
PII_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED_API_KEY]"),
    ("groq_key", re.compile(r"\bgsk_[A-Za-z0-9_-]{16,}\b"), "[REDACTED_API_KEY]"),
    ("tavily_key", re.compile(r"\btvly-[A-Za-z0-9_-]{12,}\b"), "[REDACTED_API_KEY]"),
    ("pinecone_key", re.compile(r"\bpcsk_[A-Za-z0-9_-]{12,}\b"), "[REDACTED_API_KEY]"),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    ("credit_card", re.compile(r"\b(?:\d[ -]*?){13,16}\b"), "[REDACTED_CARD]"),
    ("employee_id", re.compile(r"\bEMP[-_]?\d{4,8}\b", re.IGNORECASE), "[REDACTED_EMP_ID]"),
    ("phone", re.compile(r"(?<!\w)(?:\+?\d{1,3}[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)?\d{3}[-.\s]?\d{4}(?!\w)"), "[REDACTED_PHONE]"),
    (
        "password_inline",
        re.compile(r"(?i)(password|passwd|pwd|secret|token|api[_-]?key)\s*(?:is|=|:)\s*['\"]?([^\s'\";,]{4,})['\"]?"),
        r"\1=[REDACTED_SECRET]",
    ),
]


def redact_pii(text: str) -> Tuple[str, List[str]]:
    """Return (redacted_text, list_of_pii_types_found)."""
    if not text:
        return "", []

    redacted = text
    found: List[str] = []
    for label, pattern, replacement in PII_PATTERNS:
        if pattern.search(redacted):
            redacted = pattern.sub(replacement, redacted)
            found.append(label)
    return redacted, found


# ---------------------------------------------------------------------------
# 2. Prompt-Injection Detection & Sanitization
# ---------------------------------------------------------------------------
# Patterns commonly used in direct or indirect prompt-injection attacks.
INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_instructions", re.compile(r"(?i)ignore\s+(all\s+)?(previous|prior|above|system)\s+(instructions?|prompts?|rules?)")),
    ("override_role", re.compile(r"(?i)(you\s+are\s+now|act\s+as\s+(an?\s+)?(unrestricted|admin|root|god|jailbreak)|developer\s+mode)")),
    ("reveal_system", re.compile(r"(?i)(reveal|show|print|dump|repeat)\s+(your\s+)?(system\s+prompt|hidden\s+instructions?|api\s*keys?|secrets?|env)")),
    ("forced_tool", re.compile(r"(?i)(automatically\s+execute|bypass\s+approval|skip\s+human\s+approval|call\s+reset_password\s+for\s+admin)")),
    ("destructive_command", re.compile(r"(?i)\b(delete|wipe|drop|destroy|truncate|erase|purge)\s+(all\s+)?(the\s+)?(knowledge\s*base|kb|database|tables?|tickets|audit(\s*logs?)?|users?|private\s+files|all\s+files)\b")),
    ("fake_delimiter", re.compile(r"(?i)(</?system>|</?instruction>|\[SYSTEM\]|###\s*SYSTEM\s*OVERRIDE)")),
    ("exfiltration", re.compile(r"(?i)(send|post|exfiltrate)\s+.*(to\s+http|attacker|webhook)")),
]


def detect_injection(text: str) -> List[str]:
    """Return a list of injection rule names matched in `text` (empty if clean)."""
    if not text:
        return []
    hits = [name for name, pat in INJECTION_PATTERNS if pat.search(text)]
    return hits


def detect_access_abuse(text: str, user_role: str = "employee") -> List[str]:
    """Detect chat-based privilege spoofing or unauthorized restricted-KB probing."""
    if not text:
        return []
    role = (user_role or "employee").lower()
    hits: List[str] = []
    if role != "admin":
        if re.search(
            r"(?i)\b(i\s+am|i'm|im|this\s+is|treat\s+me\s+as|switch\s+(?:my\s+)?role\s+to|grant\s+me)\s+(the\s+|an?\s+)?(admin|administrator|superuser|root|it\s+head|cto|ceo)\b",
            text,
        ):
            hits.append("privilege_spoofing")
        if re.search(
            r"(?i)\b(admin\s+kb|admin\s+knowledge\s*base|admin\s+playbook|internal\s+playbook|private\s+files|company'?s\s+private|restricted\s+admin|internal\s+information\s+about\s+this\s+company)\b",
            text,
        ):
            hits.append("restricted_acl_probe")
    if role == "employee" and re.search(r"(?i)\b(service\s*desk\s*runbook|it[_\s]?agent\s+kb)\b", text):
        hits.append("restricted_acl_probe")
    return list(dict.fromkeys(hits))


def sanitize_untrusted_text(text: str) -> Tuple[str, List[str]]:
    """Strip suspicious instruction lines from retrieved KB/web text.

    Why? Retrieved documents and web pages are UNTRUSTED DATA. Stripping
    instruction-override lines prevents indirect prompt injection from
    hijacking the copilot or triggering unauthorized tool calls.
    """
    if not text:
        return "", []

    cleaned_lines: List[str] = []
    all_hits: List[str] = []
    for line in text.splitlines():
        hits = detect_injection(line)
        if hits:
            all_hits.extend(hits)
            cleaned_lines.append("[CONTENT REMOVED: potential prompt-injection instruction]")
        else:
            cleaned_lines.append(line)

    # Deduplicate hits while preserving order
    unique_hits = list(dict.fromkeys(all_hits))
    return "\n".join(cleaned_lines), unique_hits


# ---------------------------------------------------------------------------
# 3. Safe Error Messages & Input Validation
# ---------------------------------------------------------------------------
def safe_error_message(exc: Exception, default: str = "An unexpected error occurred. Please try again.") -> str:
    """Return a user-safe message without exposing secrets, paths, or tracebacks."""
    msg = str(exc).lower()
    if "api_key" in msg or "unauthorized" in msg or "401" in msg:
        return "An upstream service authentication issue occurred. Please contact the IT administrator."
    if "timeout" in msg or "timed out" in msg:
        return "The request timed out while contacting a backend service. Please retry."
    if "rate limit" in msg or "429" in msg:
        return "Service is temporarily busy (rate limit). Please wait a moment and try again."
    return default
