"""SSRF-safe URL validation, canonicalization, and hashing for supported platforms."""

from dataclasses import dataclass
import hashlib
import ipaddress
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse


ALLOWED_DOMAINS: dict[str, tuple[str, ...]] = {
    "instagram": ("instagram.com", "instagr.am"),
    "youtube": ("youtube.com", "youtu.be", "youtube-nocookie.com"),
    "tiktok": ("tiktok.com",),
}

# Query parameters kept for canonical identity
KEEP_QUERY_PARAMS: dict[str, set[str]] = {
    "youtube": {"v"},
    "instagram": set(),
    "tiktok": set(),
}

URL_EXTRACT_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class ValidatedUrl:
    """Validated and canonicalized media URL."""

    source: str  # instagram | youtube | tiktok
    original_url: str
    canonical_url: str
    url_hash: str


def _matches_domain(hostname: str, base_domain: str) -> bool:
    host = hostname.lower().rstrip(".")
    return host == base_domain or host.endswith(f".{base_domain}")


def _is_ip_literal(hostname: str) -> bool:
    try:
        ipaddress.ip_address(hostname.strip("[]"))
        return True
    except ValueError:
        return False


def extract_first_url(text: str) -> str | None:
    """Extract the first HTTP/HTTPS URL from free-form text."""
    match = URL_EXTRACT_RE.search(text or "")
    if not match:
        return None
    return match.group(0).rstrip(".,!?;:)")


def validate_and_normalize_url(raw_url: str) -> ValidatedUrl | None:
    """Validate URL against SSRF and domain allowlist, then canonicalize and hash it."""
    if not raw_url:
        return None

    candidate = raw_url.strip()
    try:
        parsed = urlparse(candidate)
    except ValueError:
        return None

    if parsed.scheme.lower() not in {"http", "https"}:
        return None
    if parsed.username or parsed.password:
        return None

    hostname = (parsed.hostname or "").lower()
    if not hostname or _is_ip_literal(hostname):
        return None

    source_match: str | None = None
    for source, domains in ALLOWED_DOMAINS.items():
        if any(_matches_domain(hostname, dom) for dom in domains):
            source_match = source
            break

    if source_match is None:
        return None

    # Normalize host & query params
    norm_host = hostname.removeprefix("www.").removeprefix("m.")
    path = parsed.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")

    # Canonicalize youtu.be/<id> -> youtube.com/watch?v=<id>
    query_pairs = parse_qsl(parsed.query, keep_blank_values=False)
    allowed_keys = KEEP_QUERY_PARAMS.get(source_match, set())
    if source_match == "youtube" and norm_host == "youtu.be":
        vid = path.lstrip("/").split("/")[0]
        if vid:
            norm_host = "youtube.com"
            path = "/watch"
            query_pairs = [("v", vid)]
    elif source_match == "youtube" and path.startswith("/shorts/"):
        vid = path.split("/shorts/", 1)[1].split("/")[0]
        if vid:
            path = "/watch"
            query_pairs = [("v", vid)]

    kept_params = sorted((k, v) for k, v in query_pairs if k in allowed_keys)
    norm_query = urlencode(kept_params)

    canonical_url = urlunparse(("https", norm_host, path, "", norm_query, ""))
    url_hash = hashlib.sha256(canonical_url.encode("utf-8")).hexdigest()

    return ValidatedUrl(
        source=source_match,
        original_url=candidate,
        canonical_url=canonical_url,
        url_hash=url_hash,
    )
