"""Small, dependency-free guards shared across Maria.

* ``find_secret`` is a conservative credential detector. Maria refuses to store
  anything that looks like a key or password in memories or the journal.
* ``safe_display`` neutralises terminal control characters in untrusted text.
* ``is_loopback_url`` / ``is_private_url`` classify endpoints for the privacy veil.
"""

from __future__ import annotations

import ipaddress
import re
import unicodedata
from urllib.parse import urlsplit

_SECRET_PATTERNS = [
    re.compile(r"(?i)\b(?:password|passphrase|passwd|pwd|api[ _-]?key|access[ _-]?token|auth[ _-]?token|"
               r"private[ _-]?key|secret[ _-]?key|client[ _-]?secret|bearer)\b\s*[:=]\s*\S+"),
    re.compile(r"\b(?:sk|pk|rk)-(?:proj-|live-|test-|or-v1-|ant-)?[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"\b(?:gsk|csk|nvapi|hf|xai|ghp|gho|ghu|ghs|ghr|glpat)_[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),  # JWT
    re.compile(r"\b(?:\d[ -]?){13,19}\b(?=.*(?i:card|visa|mastercard|amex|cvv))"),
]


def find_secret(text: str) -> str | None:
    """Return a short description if ``text`` appears to contain a credential."""
    if not isinstance(text, str):
        return None
    for pattern in _SECRET_PATTERNS:
        match = pattern.search(text)
        if match:
            return "possible credential (" + match.group(0)[:6] + "…)"
    return None


def redact_secrets(text: str) -> str:
    """Replace anything that looks like a credential with a marker."""
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[redacted]", text)
    return text


def safe_display(value: str) -> str:
    """Make untrusted control/format characters visible instead of executing them."""
    out: list[str] = []
    for char in str(value).replace("\r\n", "\n"):
        if char not in "\n\t" and unicodedata.category(char) in {"Cc", "Cf", "Zl", "Zp"}:
            out.append(f"\\u{ord(char):04x}")
        else:
            out.append(char)
    return "".join(out)


def _host(url: str) -> str | None:
    try:
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"}:
            return None
        return parts.hostname
    except ValueError:
        return None


def is_loopback_url(url: str) -> bool:
    host = _host(url)
    if not host:
        return False
    if host.casefold() in {"localhost", "localhost.localdomain"} or host.casefold().endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def is_private_url(url: str) -> bool:
    """Loopback or private-network (LAN) address: data stays on machines you control."""
    if is_loopback_url(url):
        return True
    host = _host(url)
    if not host:
        return False
    if host.casefold().endswith((".local", ".lan", ".home.arpa", ".internal")):
        return True
    try:
        address = ipaddress.ip_address(host)
        return address.is_private or address.is_link_local
    except ValueError:
        return False


def valid_http_url(url: str) -> bool:
    if not isinstance(url, str) or any(c.isspace() for c in url):
        return False
    try:
        parts = urlsplit(url)
        _ = parts.port
        return (parts.scheme in {"http", "https"} and bool(parts.hostname)
                and parts.username is None and parts.password is None and not parts.fragment)
    except ValueError:
        return False
