"""URL-helpers, gedeeld door crawler, checks en fixer."""
from __future__ import annotations

from urllib.parse import urljoin, urlsplit, urlunsplit

# Extensies die we nooit als HTML-pagina crawlen.
SKIP_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".svg", ".ico", ".bmp",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".zip", ".rar",
    ".gz", ".tar", ".mp3", ".mp4", ".avi", ".mov", ".webm", ".woff", ".woff2",
    ".ttf", ".eot", ".css", ".js", ".json", ".xml", ".txt", ".rss", ".atom",
}


def normalize_url(url: str) -> str:
    """Normaliseer een URL voor vergelijking/dedupe.

    - scheme en host lowercase
    - fragment eraf
    - standaardpoorten (80/443) eraf
    - lege query behouden zoals hij is (query-parameters zijn betekenisvol)
    - pad "" wordt "/"
    """
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    netloc = parts.netloc.lower()
    if scheme == "http" and netloc.endswith(":80"):
        netloc = netloc[:-3]
    elif scheme == "https" and netloc.endswith(":443"):
        netloc = netloc[:-4]
    path = parts.path or "/"
    return urlunsplit((scheme, netloc, path, parts.query, ""))


def normalize_base(url: str) -> str:
    """Normaliseer de opgegeven start-URL naar scheme://host (zonder pad)."""
    if "://" not in url:
        url = "https://" + url
    parts = urlsplit(url)
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"


def host_of(url: str) -> str:
    return urlsplit(url).netloc.lower()


def strip_www(host: str) -> str:
    return host[4:] if host.startswith("www.") else host


def same_site(url: str, base_url: str) -> bool:
    """True als de URL bij dezelfde site hoort (www en non-www tellen als gelijk)."""
    return strip_www(host_of(url)) == strip_www(host_of(base_url))


def is_http_url(url: str) -> bool:
    return urlsplit(url).scheme in ("http", "https")


def looks_like_html(url: str) -> bool:
    """False voor URL's die op basis van extensie zeker geen HTML-pagina zijn."""
    path = urlsplit(url).path.lower()
    dot = path.rfind(".")
    if dot == -1 or "/" in path[dot:]:
        return True
    return path[dot:] not in SKIP_EXTENSIONS


def resolve(base_page_url: str, href: str) -> str:
    """Maak een href absoluut ten opzichte van de pagina waarop hij staat."""
    return urljoin(base_page_url, href)


def slash_key(url: str) -> str:
    """Genormaliseerde sleutel voor URL-vergelijking die óók de trailing slash negeert.

    `normalize_url` behoudt de trailing slash (die kan betekenisvol zijn), maar voor
    het matchen van sitemap-URL's tegen interne links willen we '/x' en '/x/' als
    gelijk behandelen — WordPress-sitemaps gebruiken vaak wél een trailing slash en
    menu-links niet (of andersom).
    """
    parts = urlsplit(normalize_url(url))
    path = parts.path.rstrip("/") or "/"
    host = strip_www(parts.netloc)
    return urlunsplit((parts.scheme, host, path, parts.query, ""))


def display_url(url: str, max_len: int = 90) -> str:
    """Kort een URL in voor terminal-/rapportweergave."""
    if len(url) <= max_len:
        return url
    return url[: max_len - 1] + "…"
