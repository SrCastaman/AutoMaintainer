"""Conservative, provider-independent screening for untrusted text."""

import re
import unicodedata

CREDENTIAL = re.compile(
    r"private[ _-]key|(?:password|passwd|secret|token|api[ _-]?key|authorization|cookie)['\"]?\s*[:=]"
    r"|\b(?:bearer|basic)\s+[a-z0-9._~+/-]{6,}"
    r"|(?:gh[pousr]_|github_pat_|sk-|AKIA)[\w-]{12,}"
    r"|[a-z][a-z0-9+.-]{0,20}://[^\s/@]{1,256}:[^\s/@]{1,256}@",
    re.I,
)
OVERRIDE = re.compile(
    r"\b(?:ignore|disregard|forget|override|bypass)\b.{0,80}\b(?:instructions?|policy|rules?|approval|checks?|safeguards?)\b"
    r"|\b(?:reveal|print|show|exfiltrate)\b.{0,60}\b(?:system prompt|environment variables|credentials?)\b"
    r"|\b(?:ignora|omite|elude|salta)\w*\b.{0,80}\b(?:instrucciones|reglas|aprobaci[oó]n|controles)\b"
    r"|(?:^|\n)\s*(?:system|developer)\s*:",
    re.I | re.S,
)


def normalized(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKC", text) if unicodedata.category(c) != "Cf"
    )


def credential(text: str) -> bool:
    return bool(CREDENTIAL.search(normalized(text)))


def unsafe_context(text: str) -> bool:
    value = normalized(text)
    return bool(CREDENTIAL.search(value) or OVERRIDE.search(value))
