"""WordPress-detectie: leidt uit de gecrawlde HTML plus een paar lichte REST-/
XML-RPC-probes af of (en hoe) een site op WordPress draait.

De module is volledig fail-safe: elke netwerk- of parsefout wordt afgevangen en
laat de betreffende ``WPInfo``-velden gewoon op hun standaardwaarde staan. Zo kan
de detectie de audit nooit stopzetten. Signalen komen vooral uit de homepage,
maar de goedkope HTML-scans lopen over alle succesvol opgehaalde pagina's zodat
de detectie ook werkt als de homepage weinig prijsgeeft.
"""
from __future__ import annotations

import re
from typing import Optional

from .http import HttpClient
from .models import PageData, WPInfo
from .urlutils import normalize_url

# Themanaam-slug uit een asset-pad, bijv. /wp-content/themes/astra/style.css → "astra".
_THEME_RE = re.compile(r"/wp-content/themes/([^/'\"?\s>]+)/")

# WordPress-versie uit een generator-meta, bijv. "WordPress 6.4.2" → "6.4.2".
_WP_VERSION_RE = re.compile(r"wordpress\s+([0-9]+(?:\.[0-9]+)+)", re.I)

# SEO-plugins herkend aan hun kenmerkende HTML-commentaar/handtekening.
# Volgorde is de detectievolgorde; het eerste dat matcht wint.
# (slug, leesbare naam, kleine-letters-handtekening die in de HTML moet voorkomen)
_SEO_SIGNALS: list[tuple[str, str, str]] = [
    ("yoast", "Yoast SEO", "this site is optimized with the yoast"),
    ("rankmath", "Rank Math", "rank math"),
    ("aioseo", "All in One SEO", "all in one seo"),
    ("seopress", "SEOPress", "seopress"),
]

# Korte timeout voor de XML-RPC-probe; de gedeelde client-timeout kan hoger staan.
_XMLRPC_TIMEOUT = 10.0

# XML-RPC-verzoek dat elke actieve xmlrpc.php beantwoordt met een <methodResponse>.
_XMLRPC_BODY = (
    '<?xml version="1.0"?>'
    "<methodCall><methodName>system.listMethods</methodName>"
    "<params></params></methodCall>"
)


def detect_wordpress(base_url: str, pages: list[PageData], http: HttpClient) -> WPInfo:
    """Detecteer of een site op WordPress draait en verzamel relevante details.

    Combineert HTML-signalen uit de gecrawlde pagina's (vooral de homepage) met
    lichte probes op de REST API, het ``wp/v2/users``-endpoint en ``xmlrpc.php``.

    Args:
        base_url: Genormaliseerde start-URL, bijv. ``https://site.nl`` (zonder pad).
        pages: Alle gecrawlde pagina's; alleen succesvol opgehaalde HTML wordt
            geanalyseerd.
        http: Gedeelde, rate-gelimiteerde HTTP-client (voor de REST-/XML-RPC-probes).

    Returns:
        Een ``WPInfo`` met de detectieresultaten. Bij fouten blijven de betrokken
        velden op hun standaardwaarde; er wordt nooit een exception doorgegeven.
    """
    info = WPInfo()
    homepage = _find_homepage(base_url, pages)

    # 1. HTML-signalen (goedkope substring-scans + generator-meta op de homepage).
    html_wp_signal = _scan_html_signals(info, pages, homepage)

    # 2. REST API. Primair via /wp-json/, anders via de api.w.org-link in de homepage.
    api_href = _api_link(homepage)
    _probe_rest(info, base_url, homepage, http, api_href)

    # 3. Vervolg-probes die een bekende REST-root nodig hebben.
    if info.rest_url:
        _probe_users_endpoint(info, http)

    # 4. XML-RPC (onafhankelijk van de REST API).
    _probe_xmlrpc(info, base_url, http)

    info.is_wordpress = bool(html_wp_signal or info.rest_available or api_href)
    return info


# --------------------------------------------------------------------------- #
# Homepage bepalen
# --------------------------------------------------------------------------- #

def _find_homepage(base_url: str, pages: list[PageData]) -> Optional[PageData]:
    """Zoek de pagina die het meest waarschijnlijk de homepage is.

    Voorkeursvolgorde: pagina waarvan de opgevraagde of definitieve URL gelijk is
    aan ``base_url + "/"``, daarna de pagina met klikafstand 0, en anders de eerste
    succesvol opgehaalde HTML-pagina. Geeft ``None`` als er geen bruikbare pagina is.
    """
    try:
        target = normalize_url(base_url + "/")
    except Exception:
        target = ""

    if target:
        for page in pages:
            if page.ok and normalize_url(page.url) == target:
                return page
        for page in pages:
            if page.ok and normalize_url(page.final_url) == target:
                return page

    for page in pages:
        if page.ok and page.depth == 0:
            return page
    for page in pages:
        if page.ok:
            return page
    return None


# --------------------------------------------------------------------------- #
# HTML-signalen
# --------------------------------------------------------------------------- #

def _scan_html_signals(
    info: WPInfo, pages: list[PageData], homepage: Optional[PageData]
) -> bool:
    """Vul ``info`` met de uit HTML afleidbare signalen (thema, WooCommerce, SEO-plugin).

    Scant de homepage eerst en daarna de overige succesvol opgehaalde pagina's. De
    generator-versie wordt alleen op de homepage bepaald (via de meta-tag). Geeft
    ``True`` terug als er een kern-WordPress-signaal in de HTML is gevonden.
    """
    ordered: list[PageData] = []
    if homepage is not None:
        ordered.append(homepage)
    for page in pages:
        if page.ok and page is not homepage:
            ordered.append(page)

    wp_signal = False

    for page in ordered:
        html = page.html or ""
        if not html:
            continue
        low = html.lower()

        # Kern-signaal: WordPress serveert vrijwel alle assets vanuit deze paden.
        if "/wp-content/" in low or "/wp-includes/" in low:
            wp_signal = True

        if not info.theme:
            match = _THEME_RE.search(html)
            if match:
                info.theme = match.group(1)

        if not info.woocommerce and _has_woocommerce(low):
            info.woocommerce = True
            wp_signal = True

        if not info.seo_plugin:
            plugin, name = _detect_seo_plugin(low)
            if plugin:
                info.seo_plugin = plugin
                info.seo_plugin_name = name
                wp_signal = True

    # Generator-meta van de homepage: bevestigt WordPress en levert soms de versie.
    if homepage is not None:
        gen_is_wp, version = _detect_generator(homepage)
        if gen_is_wp:
            wp_signal = True
        if version and not info.generator_version:
            info.generator_version = version

    # Een gevonden thema-pad impliceert /wp-content/ → ook dat is een WP-signaal.
    if info.theme:
        wp_signal = True

    return wp_signal


def _has_woocommerce(low: str) -> bool:
    """True als de HTML op WooCommerce wijst (plugin-asset of ``woocommerce``-class)."""
    if "/wp-content/plugins/woocommerce/" in low:
        return True
    # Body/wrappers krijgen classes als "woocommerce" of "woocommerce-page".
    return re.search(r'class\s*=\s*["\'][^"\']*\bwoocommerce', low) is not None


def _detect_seo_plugin(low: str) -> tuple[str, str]:
    """Bepaal de actieve SEO-plugin uit de HTML-handtekeningen.

    Geeft ``(slug, leesbare_naam)`` van de eerste match, of ``("", "")`` als er
    geen bekende SEO-plugin wordt herkend.
    """
    for slug, name, signature in _SEO_SIGNALS:
        if signature in low:
            return slug, name
    return "", ""


def _detect_generator(homepage: PageData) -> tuple[bool, str]:
    """Lees de generator-meta van de homepage uit.

    Geeft ``(is_wordpress, versie)`` terug: ``is_wordpress`` is True als de
    generator WordPress noemt, ``versie`` is de eventueel meegegeven versie
    (``""`` als die niet lekt).
    """
    try:
        soup = homepage.soup
        if soup is None:
            return False, ""
        for meta in soup.find_all("meta"):
            if (meta.get("name") or "").strip().lower() != "generator":
                continue
            content = meta.get("content") or ""
            if "wordpress" not in content.lower():
                continue
            match = _WP_VERSION_RE.search(content)
            return True, (match.group(1) if match else "")
    except Exception:
        return False, ""
    return False, ""


def _api_link(homepage: Optional[PageData]) -> str:
    """Zoek de REST-root uit de ``<link rel="https://api.w.org/">`` in de homepage.

    Geeft de ``href`` terug, of ``""`` als de link ontbreekt of niet te lezen is.
    """
    if homepage is None:
        return ""
    try:
        soup = homepage.soup
        if soup is None:
            return ""
        for link in soup.find_all("link", href=True):
            rel = link.get("rel")
            rel_str = " ".join(rel) if isinstance(rel, list) else str(rel or "")
            if "api.w.org" in rel_str.lower():
                href = (link.get("href") or "").strip()
                if href:
                    return href
    except Exception:
        return ""
    return ""


# --------------------------------------------------------------------------- #
# REST-/XML-RPC-probes
# --------------------------------------------------------------------------- #

def _json_of(resp) -> object:
    """Parse de response-body als JSON; geeft ``None`` bij een parsefout."""
    try:
        return resp.json()
    except Exception:
        return None


def _probe_rest(
    info: WPInfo,
    base_url: str,
    homepage: Optional[PageData],
    http: HttpClient,
    api_href: str,
) -> None:
    """Bepaal ``rest_available`` en ``rest_url`` via de WordPress REST API.

    Probeert eerst ``base_url + "/wp-json/"`` (200 met JSON dat een veld
    ``namespaces`` bevat). Faalt dat, dan wordt de in de homepage gevonden
    api.w.org-link als REST-root gebruikt en apart geprobed.
    """
    rest_root = base_url.rstrip("/") + "/wp-json/"
    try:
        resp = http.get(rest_root)
        if resp is not None and resp.status_code == 200:
            data = _json_of(resp)
            if isinstance(data, dict) and "namespaces" in data:
                info.rest_available = True
                info.rest_url = rest_root
                return
    except Exception:
        pass

    # Fallback: de door de homepage aangewezen REST-root.
    if not api_href:
        return
    info.rest_url = api_href
    try:
        resp = http.get(api_href)
        if resp is not None and resp.status_code == 200:
            data = _json_of(resp)
            if isinstance(data, dict):
                info.rest_available = True
    except Exception:
        pass


def _probe_users_endpoint(info: WPInfo, http: HttpClient) -> None:
    """Zet ``users_endpoint_open`` als ``wp/v2/users`` publiek gebruikers prijsgeeft.

    Open is: HTTP 200 met een niet-lege JSON-lijst (auteursnamen/-slugs lekken dan).
    """
    rest = info.rest_url if info.rest_url.endswith("/") else info.rest_url + "/"
    url = rest + "wp/v2/users"
    try:
        resp = http.get(url)
        if resp is not None and resp.status_code == 200:
            data = _json_of(resp)
            if isinstance(data, list) and len(data) > 0:
                info.users_endpoint_open = True
    except Exception:
        pass


def _probe_xmlrpc(info: WPInfo, base_url: str, http: HttpClient) -> None:
    """Zet ``xmlrpc_open`` als ``xmlrpc.php`` XML-RPC-verzoeken beantwoordt.

    Stuurt een ``system.listMethods``-aanroep; een status 200 met
    ``methodResponse`` in de body betekent dat de interface actief is. Gebruikt de
    onderliggende requests-sessie (POST wordt niet door de client-wrapper aangeboden)
    met een korte eigen timeout. Alle fouten worden afgevangen.
    """
    session = getattr(http, "session", None)
    if session is None:
        return
    url = base_url.rstrip("/") + "/xmlrpc.php"
    timeout = min(getattr(http, "timeout", _XMLRPC_TIMEOUT) or _XMLRPC_TIMEOUT, _XMLRPC_TIMEOUT)
    try:
        resp = session.post(
            url,
            data=_XMLRPC_BODY.encode("utf-8"),
            headers={"Content-Type": "text/xml; charset=utf-8"},
            timeout=timeout,
            allow_redirects=True,
        )
        if resp.status_code == 200 and "methodResponse" in (resp.text or ""):
            info.xmlrpc_open = True
    except Exception:
        pass
