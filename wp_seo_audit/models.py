"""Kern-datamodellen voor wp-seo-audit.

Alle modules (crawler, checks, rapportage, fixer) werken met deze typen.
Gebruikersgerichte tekst (titels, beschrijvingen, aanbevelingen) is Nederlands;
identifiers en code-commentaar zijn Engels.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from bs4 import BeautifulSoup


class Priority(str, Enum):
    """Prioriteit van een bevinding. Lager nummer = eerst oppakken."""

    P0 = "P0"  # kritiek: blokkeert indexatie of schaadt de site acuut
    P1 = "P1"  # hoog: duidelijk meetbare SEO-impact
    P2 = "P2"  # middel: verbetert ranking/CTR maar niet blokkerend
    P3 = "P3"  # laag: netheid, kleine winst

    @property
    def label(self) -> str:
        return {
            Priority.P0: "Kritiek",
            Priority.P1: "Hoog",
            Priority.P2: "Middel",
            Priority.P3: "Laag",
        }[self]

    @property
    def sort_key(self) -> int:
        return int(self.value[1])


class SiteType(str, Enum):
    WEBSHOP = "webshop"
    LEADGEN = "lead-generatie"
    LOCAL = "lokaal-bedrijf"
    BLOG = "blog"
    PORTFOLIO = "portfolio"
    NEWS = "nieuws"
    SAAS = "saas"
    GENERIC = "algemeen"


class FixType(str, Enum):
    """Wat de fixer via de WordPress REST API kan aanpassen.

    MANUAL betekent: niet veilig/zinvol automatisch te fixen — alleen advies.
    """

    SEO_TITLE = "seo_title"              # SEO-title in Yoast/RankMath/SEOPress-meta (vereist bridge-plugin)
    SEO_DESCRIPTION = "seo_description"  # meta description in SEO-plugin-meta (vereist bridge-plugin)
    ALT_TEXT = "alt_text"                # alt-tekst van media (native /wp/v2/media, geen bridge nodig)
    SLUG = "slug"                        # post/page slug (native, let op: maakt redirect nodig)
    MANUAL = "manual"


# Fix-types die de fixer daadwerkelijk kan uitvoeren.
AUTO_FIX_TYPES = {FixType.SEO_TITLE, FixType.SEO_DESCRIPTION, FixType.ALT_TEXT, FixType.SLUG}


@dataclass
class FixTarget:
    """Eén concrete, uitvoerbare aanpassing op één URL/object."""

    url: str                      # pagina-URL waarop het probleem speelt
    current: str = ""             # huidige waarde zoals aangetroffen tijdens de audit ("" = ontbreekt)
    proposed: str = ""            # voorgestelde nieuwe waarde (wordt door de suggestie-laag gevuld)
    media_src: Optional[str] = None  # bij ALT_TEXT: de src van de afbeelding
    note: str = ""                # korte NL-toelichting bij dit specifieke voorstel

    def to_dict(self) -> dict[str, Any]:
        d = {"url": self.url, "current": self.current, "proposed": self.proposed}
        if self.media_src:
            d["media_src"] = self.media_src
        if self.note:
            d["note"] = self.note
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "FixTarget":
        return cls(
            url=d["url"],
            current=d.get("current", ""),
            proposed=d.get("proposed", ""),
            media_src=d.get("media_src"),
            note=d.get("note", ""),
        )


@dataclass
class Finding:
    """Eén bevinding uit de audit, met prioriteit en (waar mogelijk) fix-voorstellen."""

    code: str                     # stabiel, bijv. "TITLE_MISSING"
    priority: Priority
    category: str                 # "techniek" | "on-page" | "content" | "afbeeldingen" | "links"
                                  # | "structured-data" | "social" | "performance" | "wordpress"
    title: str                    # NL, kort, bijv. "Meta description ontbreekt"
    description: str              # NL, wat is er aan de hand en waarom is het een probleem
    recommendation: str           # NL, wat moet er gebeuren
    urls: list[str] = field(default_factory=list)   # betrokken URL's (max ~25 in rapport, wel volledige lijst hier)
    impact: int = 3               # 1 (klein) .. 5 (groot)
    effort: int = 2               # 1 (triviaal) .. 5 (project)
    fix_type: FixType = FixType.MANUAL
    targets: list[FixTarget] = field(default_factory=list)  # alleen gevuld als fix_type != MANUAL

    @property
    def fixable(self) -> bool:
        return self.fix_type in AUTO_FIX_TYPES and bool(self.targets)

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "priority": self.priority.value,
            "category": self.category,
            "title": self.title,
            "description": self.description,
            "recommendation": self.recommendation,
            "impact": self.impact,
            "effort": self.effort,
            "urls": self.urls,
            "fix_type": self.fix_type.value,
            "fixable": self.fixable,
            "targets": [t.to_dict() for t in self.targets],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Finding":
        return cls(
            code=d["code"],
            priority=Priority(d["priority"]),
            category=d.get("category", "techniek"),
            title=d.get("title", d["code"]),
            description=d.get("description", ""),
            recommendation=d.get("recommendation", ""),
            urls=list(d.get("urls", [])),
            impact=int(d.get("impact", 3)),
            effort=int(d.get("effort", 2)),
            fix_type=FixType(d.get("fix_type", "manual")),
            targets=[FixTarget.from_dict(t) for t in d.get("targets", [])],
        )


@dataclass
class PageData:
    """Eén opgehaalde pagina, inclusief geparste HTML."""

    url: str                      # opgevraagde URL (genormaliseerd)
    final_url: str                # URL na redirects
    status: int                   # HTTP-status van het uiteindelijke antwoord; 0 = netwerkfout
    redirect_chain: list[str] = field(default_factory=list)  # tussenliggende URL's (exclusief final)
    headers: dict[str, str] = field(default_factory=dict)    # response headers (lowercase keys)
    html: str = ""                # lege string bij niet-HTML of fout
    fetch_time_ms: float = 0.0
    size_bytes: int = 0
    depth: int = 0                # klikafstand vanaf homepage (sitemap-seeds krijgen depth 1)
    discovered_from: Optional[str] = None
    error: str = ""               # NL-omschrijving bij netwerkfout
    _soup: Optional[BeautifulSoup] = field(default=None, repr=False, compare=False)

    @property
    def ok(self) -> bool:
        return self.status == 200 and bool(self.html)

    @property
    def soup(self) -> Optional[BeautifulSoup]:
        """Lazy geparste BeautifulSoup van de HTML (lxml-parser). None als geen HTML."""
        if self._soup is None and self.html:
            self._soup = BeautifulSoup(self.html, "lxml")
        return self._soup


@dataclass
class SitemapInfo:
    url: str
    status: int = 0
    is_index: bool = False
    urls: list[str] = field(default_factory=list)   # loc-waarden (bij index: child-sitemap-URL's staan in children)
    children: list[str] = field(default_factory=list)
    error: str = ""               # parse-/haal-fout, NL


@dataclass
class WPInfo:
    """Wat we over de WordPress-installatie weten (uit HTML + REST-probes)."""

    is_wordpress: bool = False
    generator_version: str = ""       # WP-versie als die lekt via generator-meta
    rest_available: bool = False      # /wp-json/ bereikbaar
    rest_url: str = ""                # root van de REST API, bijv. https://site.nl/wp-json/
    seo_plugin: str = ""              # "yoast" | "rankmath" | "aioseo" | "seopress" | "" (geen gedetecteerd)
    seo_plugin_name: str = ""         # leesbare naam, bijv. "Yoast SEO"
    theme: str = ""                   # themanaam indien afleidbaar uit asset-paden
    woocommerce: bool = False
    xmlrpc_open: bool = False
    users_endpoint_open: bool = False  # /wp-json/wp/v2/users publiek toegankelijk

    def to_dict(self) -> dict[str, Any]:
        return {
            "is_wordpress": self.is_wordpress,
            "generator_version": self.generator_version,
            "rest_available": self.rest_available,
            "rest_url": self.rest_url,
            "seo_plugin": self.seo_plugin,
            "seo_plugin_name": self.seo_plugin_name,
            "theme": self.theme,
            "woocommerce": self.woocommerce,
            "xmlrpc_open": self.xmlrpc_open,
            "users_endpoint_open": self.users_endpoint_open,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "WPInfo":
        obj = cls()
        for k, v in d.items():
            if hasattr(obj, k):
                setattr(obj, k, v)
        return obj


@dataclass
class SiteTypeResult:
    site_type: SiteType = SiteType.GENERIC
    confidence: float = 0.0           # 0..1
    scores: dict[str, float] = field(default_factory=dict)  # site_type.value -> score
    signals: list[str] = field(default_factory=list)        # NL-omschrijvingen van gevonden signalen
    overridden: bool = False          # True als de gebruiker --site-type meegaf


@dataclass
class AuditConfig:
    max_pages: int = 150
    delay: float = 0.5                # seconden tussen requests naar dezelfde host
    timeout: float = 15.0
    user_agent: str = "wp-seo-audit/1.0 (+https://github.com/dstouthamer/ai)"
    respect_robots: bool = True
    check_external_links: bool = True
    external_link_sample: int = 30    # max aantal externe links dat we HEAD'en
    image_sample: int = 40            # max aantal afbeeldingen dat we HEAD'en
    site_type_override: Optional[SiteType] = None
    ai_suggest: bool = False          # betere tekstvoorstellen via Claude API (vereist ANTHROPIC_API_KEY)


@dataclass
class AuditContext:
    """Alles wat een Check nodig heeft om te draaien."""

    base_url: str                     # genormaliseerde start-URL, bijv. https://site.nl
    config: AuditConfig
    pages: list[PageData] = field(default_factory=list)       # alle gecrawlde pagina's (ook fouten)
    robots_txt: Optional[str] = None
    robots_status: int = 0
    sitemaps: list[SitemapInfo] = field(default_factory=list)
    sitemap_urls: set[str] = field(default_factory=set)       # alle URL's uit alle sitemaps
    site_type: SiteTypeResult = field(default_factory=SiteTypeResult)
    wp: WPInfo = field(default_factory=WPInfo)
    http: Any = None                  # HttpClient — voor extra requests tijdens checks (rate-limited)
    resource_status: dict[str, int] = field(default_factory=dict)  # cache: url -> HTTP-status (HEAD/GET)

    @property
    def html_pages(self) -> list[PageData]:
        """Alleen succesvol opgehaalde HTML-pagina's (status 200 met inhoud)."""
        return [p for p in self.pages if p.ok]


@dataclass
class AuditResult:
    base_url: str
    started_at: str                   # ISO-8601
    finished_at: str = ""
    config: Optional[AuditConfig] = None
    site_type: SiteTypeResult = field(default_factory=SiteTypeResult)
    wp: WPInfo = field(default_factory=WPInfo)
    findings: list[Finding] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)  # pagina-aantallen, statuscodes, timings

    def sorted_findings(self) -> list[Finding]:
        """Gesorteerd op prioriteit, dan impact (hoog eerst), dan inspanning (laag eerst)."""
        return sorted(
            self.findings,
            key=lambda f: (f.priority.sort_key, -f.impact, f.effort, f.code),
        )


PLAN_VERSION = 1


def plan_to_json(result: AuditResult) -> str:
    """Serialiseer het verbeterplan naar JSON (input voor `wp-seo-audit fix`)."""
    doc = {
        "version": PLAN_VERSION,
        "tool": "wp-seo-audit",
        "base_url": result.base_url,
        "started_at": result.started_at,
        "finished_at": result.finished_at,
        "site_type": result.site_type.site_type.value,
        "site_type_confidence": round(result.site_type.confidence, 2),
        "wp": result.wp.to_dict(),
        "stats": result.stats,
        "findings": [f.to_dict() for f in result.sorted_findings()],
    }
    return json.dumps(doc, ensure_ascii=False, indent=2)


def plan_from_json(text: str) -> dict[str, Any]:
    """Lees en valideer een plan-JSON. Geeft het dict terug; raise't ValueError bij een onbruikbaar plan."""
    doc = json.loads(text)
    if not isinstance(doc, dict) or doc.get("tool") != "wp-seo-audit":
        raise ValueError("Dit bestand is geen wp-seo-audit-plan (veld 'tool' ontbreekt of klopt niet).")
    if doc.get("version") != PLAN_VERSION:
        raise ValueError(
            f"Planversie {doc.get('version')!r} wordt niet ondersteund door deze programmaversie "
            f"(verwacht: {PLAN_VERSION}). Draai de audit opnieuw."
        )
    if "base_url" not in doc or "findings" not in doc:
        raise ValueError("Plan mist verplichte velden ('base_url', 'findings').")
    doc["findings"] = [Finding.from_dict(f) for f in doc["findings"]]
    return doc
