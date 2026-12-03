"""Crawler: haalt robots.txt, sitemaps en pagina's op voor de audit.

De crawler is fail-safe: netwerk- en parsefouten worden netjes afgevangen en
belanden in de bijbehorende dataklasse (``PageData.error`` / ``SitemapInfo.error``),
zodat één kapotte pagina of sitemap de hele audit nooit stopzet.
"""
from __future__ import annotations

import re
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Optional
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup

from .http import HttpClient
from .models import AuditConfig, PageData, SitemapInfo
from .urlutils import (
    is_http_url,
    looks_like_html,
    normalize_url,
    resolve,
    same_site,
)

# Grenzen aan de sitemap-verkenning zodat een enorme site de audit niet ophangt.
_MAX_CHILD_SITEMAPS = 10
_MAX_SITEMAP_URLS = 2000

# Standaardlocaties die we proberen als robots.txt geen Sitemap:-regel bevat.
_DEFAULT_SITEMAP_PATHS = ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml")


@dataclass
class CrawlResult:
    """Resultaat van één crawl: pagina's, robots.txt en sitemaps."""

    pages: list[PageData] = field(default_factory=list)
    robots_txt: Optional[str] = None
    robots_status: int = 0
    robots_parser: Optional[RobotFileParser] = None
    sitemaps: list[SitemapInfo] = field(default_factory=list)
    sitemap_urls: set[str] = field(default_factory=set)


def crawl(
    base_url: str,
    http: HttpClient,
    config: AuditConfig,
    on_progress: Optional[Callable[[str], None]] = None,
) -> CrawlResult:
    """Crawl een site vanaf ``base_url`` en verzamel pagina's, robots.txt en sitemaps.

    Args:
        base_url: Al genormaliseerde start-URL (``urlutils.normalize_base``), bijv.
            ``https://site.nl``. De crawl begint bij ``base_url + "/"``.
        http: Gedeelde, rate-gelimiteerde HTTP-client.
        config: Audit-instellingen (o.a. ``max_pages`` en ``respect_robots``).
        on_progress: Optionele callback die per opgehaalde pagina een
            voortgangsregel ``"[n/max] url"`` krijgt.

    Returns:
        Een ``CrawlResult`` met alle bezochte pagina's (ook fouten, 4xx/5xx en
        redirect-eindpunten), de robots.txt-informatie en de gevonden sitemaps.
    """
    homepage = normalize_url(base_url + "/")

    robots_txt, robots_status, robots_parser = _fetch_robots(base_url, http)

    robots_sitemaps = _sitemaps_from_robots(base_url, robots_txt, robots_parser)
    sitemaps, sitemap_urls = _discover_sitemaps(base_url, http, robots_sitemaps)

    pages = _crawl_pages(
        base_url=base_url,
        homepage=homepage,
        http=http,
        config=config,
        sitemap_urls=sitemap_urls,
        robots_parser=robots_parser,
        on_progress=on_progress,
    )

    return CrawlResult(
        pages=pages,
        robots_txt=robots_txt,
        robots_status=robots_status,
        robots_parser=robots_parser,
        sitemaps=sitemaps,
        sitemap_urls=sitemap_urls,
    )


# --------------------------------------------------------------------------- #
# robots.txt
# --------------------------------------------------------------------------- #

def _fetch_robots(
    base_url: str, http: HttpClient
) -> tuple[Optional[str], int, Optional[RobotFileParser]]:
    """Haal robots.txt op en parse het.

    Geeft ``(inhoud_of_None, status, parser_of_None)`` terug. De parser is alleen
    gezet als robots.txt met status 200 kon worden gelezen; bij 404/fout blijft hij
    ``None`` (dan gelden er geen crawl-beperkingen).
    """
    resp = http.get(base_url + "/robots.txt")
    if resp is None:
        return None, 0, None

    status = resp.status_code
    if status != 200:
        return None, status, None

    try:
        text = resp.text
    except Exception:
        return None, status, None

    parser: Optional[RobotFileParser] = None
    try:
        parser = RobotFileParser()
        parser.parse(text.splitlines())
    except Exception:
        parser = None
    return text, status, parser


def _sitemaps_from_robots(
    base_url: str, robots_txt: Optional[str], parser: Optional[RobotFileParser]
) -> list[str]:
    """Verzamel de ``Sitemap:``-URL's uit robots.txt (via parser én regex-fallback)."""
    found: list[str] = []

    if parser is not None:
        try:
            declared = parser.site_maps()
            if declared:
                found.extend(declared)
        except Exception:
            pass

    if robots_txt:
        for match in re.finditer(r"(?im)^[ \t]*Sitemap[ \t]*:[ \t]*(\S+)", robots_txt):
            found.append(match.group(1).strip())

    result: list[str] = []
    seen: set[str] = set()
    for candidate in found:
        absolute = resolve(base_url + "/", candidate.strip())
        if is_http_url(absolute) and absolute not in seen:
            seen.add(absolute)
            result.append(absolute)
    return result


# --------------------------------------------------------------------------- #
# Sitemaps
# --------------------------------------------------------------------------- #

def _discover_sitemaps(
    base_url: str, http: HttpClient, robots_sitemaps: list[str]
) -> tuple[list[SitemapInfo], set[str]]:
    """Ontdek en lees sitemaps; volg indexen recursief.

    Gebruikt de ``Sitemap:``-regels uit robots.txt indien aanwezig, anders de
    standaardlocaties. Index-sitemaps worden gevolgd tot maximaal
    ``_MAX_CHILD_SITEMAPS`` child-sitemaps en ``_MAX_SITEMAP_URLS`` URL's totaal.
    """
    if robots_sitemaps:
        candidates = list(dict.fromkeys(robots_sitemaps))
        from_robots = True
    else:
        candidates = [base_url + path for path in _DEFAULT_SITEMAP_PATHS]
        from_robots = False

    sitemaps: list[SitemapInfo] = []
    sitemap_urls: set[str] = set()
    visited: set[str] = set()

    queue: deque[tuple[str, bool]] = deque()
    for candidate in candidates:
        norm = normalize_url(candidate)
        if norm not in visited:
            visited.add(norm)
            queue.append((candidate, False))

    children_followed = 0
    while queue:
        url, is_child = queue.popleft()
        info = _fetch_sitemap(http, url)

        # Standaardlocaties (niet uit robots) die geen echte sitemap blijken,
        # negeren we stil: een ontbrekende /sitemap.xml is geen fout.
        if not from_robots and not is_child:
            if info.status != 200 or (not info.is_index and not info.urls):
                continue

        sitemaps.append(info)

        if info.is_index:
            for child in info.children:
                if children_followed >= _MAX_CHILD_SITEMAPS:
                    break
                norm = normalize_url(child)
                if norm in visited:
                    continue
                visited.add(norm)
                children_followed += 1
                queue.append((child, True))
        else:
            for loc in info.urls:
                if len(sitemap_urls) >= _MAX_SITEMAP_URLS:
                    break
                sitemap_urls.add(loc)

        if len(sitemap_urls) >= _MAX_SITEMAP_URLS:
            break

    return sitemaps, sitemap_urls


def _fetch_sitemap(http: HttpClient, url: str) -> SitemapInfo:
    """Haal één sitemap op en parse hem naar een ``SitemapInfo`` (fouten in ``error``)."""
    info = SitemapInfo(url=url)

    resp = http.get(url)
    if resp is None:
        info.status = 0
        info.error = f"Sitemap kon niet worden opgehaald: {http.last_error or 'netwerkfout'}."
        return info

    info.status = resp.status_code
    if resp.status_code != 200:
        info.error = f"Sitemap gaf HTTP-status {resp.status_code} in plaats van 200."
        return info

    try:
        is_index, locs = _parse_sitemap_xml(resp.content)
    except Exception as exc:
        info.error = f"Sitemap kon niet als XML worden gelezen: {exc}."
        return info

    info.is_index = is_index
    if is_index:
        info.children = locs
    else:
        info.urls = locs

    if not locs:
        info.error = "Sitemap bevat geen bruikbare URL's (mogelijk leeg of geen geldige XML)."
    return info


def _parse_sitemap_xml(content: bytes) -> tuple[bool, list[str]]:
    """Parse sitemap-XML robuust (namespace-onafhankelijk).

    Geeft ``(is_index, locs)`` terug. Bij een index zijn ``locs`` de child-sitemap-URL's,
    anders de pagina-URL's. Zoekt op tags die eindigen op ``sitemap`` (index-signaal)
    en ``loc`` (de URL-waarden), zodat namespaces niet in de weg zitten.
    """
    soup = BeautifulSoup(content, "xml")

    # Een sitemap-index bevat <sitemap>-elementen; een gewone sitemap <url>-elementen.
    index_entries = soup.find_all(
        lambda tag: tag.name is not None and tag.name.lower().endswith("sitemap")
    )
    is_index = len(index_entries) > 0

    locs: list[str] = []
    for tag in soup.find_all(
        lambda t: t.name is not None and t.name.lower().endswith("loc")
    ):
        text = tag.get_text(strip=True)
        if text:
            locs.append(text)
    return is_index, locs


# --------------------------------------------------------------------------- #
# Pagina's (BFS)
# --------------------------------------------------------------------------- #

def _crawl_pages(
    base_url: str,
    homepage: str,
    http: HttpClient,
    config: AuditConfig,
    sitemap_urls: set[str],
    robots_parser: Optional[RobotFileParser],
    on_progress: Optional[Callable[[str], None]],
) -> list[PageData]:
    """Breadth-first crawl vanaf de homepage, aangevuld met sitemap-seeds (depth 1)."""
    user_agent = config.user_agent or "*"

    pages: list[PageData] = []
    seen: set[str] = {homepage}
    queue: deque[tuple[str, int, Optional[str]]] = deque()
    queue.append((homepage, 0, None))

    # Sitemap-URL's als seeds: klikafstand 1, geen ontdekkende pagina.
    for raw in sitemap_urls:
        url = normalize_url(raw)
        if url in seen:
            continue
        if not is_http_url(url) or not same_site(url, base_url) or not looks_like_html(url):
            continue
        seen.add(url)
        queue.append((url, 1, None))

    while queue and len(pages) < config.max_pages:
        url, depth, discovered_from = queue.popleft()

        # Door robots.txt verboden URL's overslaan — maar de homepage altijd crawlen.
        if (
            config.respect_robots
            and robots_parser is not None
            and url != homepage
            and not _robots_allows(robots_parser, user_agent, url)
        ):
            continue

        page = _fetch_page(http, url, depth, discovered_from)
        pages.append(page)
        if on_progress is not None:
            on_progress(f"[{len(pages)}/{config.max_pages}] {url}")

        # Alleen doorcrawlen op eigen-site HTML-pagina's. Een redirect naar een
        # externe host is opgeslagen, maar daar volgen we geen links van.
        if not page.html:
            continue
        if not same_site(page.final_url, base_url):
            continue

        for link in _extract_links(page):
            if link in seen:
                continue
            if not is_http_url(link) or not same_site(link, base_url) or not looks_like_html(link):
                continue
            seen.add(link)
            queue.append((link, depth + 1, page.final_url))

    return pages


def _robots_allows(parser: RobotFileParser, user_agent: str, url: str) -> bool:
    """Veilige wrapper om ``RobotFileParser.can_fetch`` (bij twijfel: toestaan)."""
    try:
        return parser.can_fetch(user_agent, url)
    except Exception:
        return True


def _fetch_page(
    http: HttpClient, url: str, depth: int, discovered_from: Optional[str]
) -> PageData:
    """Haal één pagina op en bouw een ``PageData``; netwerkfout => status 0 met ``error``."""
    start = time.monotonic()
    resp = http.get(url)
    fetch_time_ms = (time.monotonic() - start) * 1000.0

    if resp is None:
        return PageData(
            url=url,
            final_url=url,
            status=0,
            fetch_time_ms=fetch_time_ms,
            depth=depth,
            discovered_from=discovered_from,
            error=http.last_error or "Onbekende netwerkfout.",
        )

    headers = {key.lower(): value for key, value in resp.headers.items()}

    html = ""
    if "text/html" in headers.get("content-type", "").lower():
        try:
            html = resp.text
        except Exception:
            html = ""

    try:
        size_bytes = len(resp.content)
    except Exception:
        size_bytes = 0

    return PageData(
        url=url,
        final_url=resp.url,
        status=resp.status_code,
        redirect_chain=[r.url for r in resp.history],
        headers=headers,
        html=html,
        fetch_time_ms=fetch_time_ms,
        size_bytes=size_bytes,
        depth=depth,
        discovered_from=discovered_from,
    )


def _extract_links(page: PageData) -> list[str]:
    """Haal genormaliseerde ``<a href>``-links uit een pagina.

    Slaat ``mailto:``, ``tel:``, ``javascript:`` en pure fragmenten (``#...``) over.
    Links worden absoluut gemaakt ten opzichte van de definitieve pagina-URL.
    """
    soup = page.soup
    if soup is None:
        return []

    base = page.final_url or page.url
    links: list[str] = []
    for anchor in soup.find_all("a", href=True):
        href = (anchor.get("href") or "").strip()
        if not href or href.startswith("#"):
            continue
        if href.lower().startswith(("mailto:", "tel:", "javascript:")):
            continue
        try:
            absolute = resolve(base, href)
        except Exception:
            continue
        if not is_http_url(absolute):
            continue
        links.append(normalize_url(absolute))
    return links
