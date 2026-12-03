"""Link-checks: kapotte interne/externe links, weespagina's, diepte, ankers."""
from __future__ import annotations

from collections import defaultdict
from urllib.parse import urlsplit

from ..models import Finding, Priority
from ..urlutils import normalize_url, resolve, same_site, slash_key
from .base import Check
from ._util import clean, examples, pages_label

# Externe HEAD-statussen die op een blokkade wijzen, niet op een kapotte link.
_BLOCK_STATUSES = {401, 403, 405, 406, 429, 999}

_GENERIC_ANCHORS = {
    "klik hier", "lees meer", "hier", "meer", "read more", "click here",
    "meer lezen", "verder lezen", "lees verder", "link", "deze link",
}


class LinkChecks(Check):
    name = "Interne en externe links"
    category = "links"

    def run(self, ctx) -> list[Finding]:
        out: list[Finding] = []

        # Statusindex van gecrawlde pagina's.
        status_by_url: dict[str, int] = {}
        for p in ctx.pages:
            status_by_url[normalize_url(p.final_url)] = p.status
            status_by_url.setdefault(normalize_url(p.url), p.status)

        internal_targets: dict[str, set[str]] = defaultdict(set)   # target -> bronpagina's
        external_targets: dict[str, set[str]] = defaultdict(set)
        nofollow_internal: set[str] = set()
        anchor_total = 0
        anchor_generic = 0

        for p in ctx.html_pages:
            soup = p.soup
            if soup is None:
                continue
            for a in soup.find_all("a", href=True):
                href = (a.get("href") or "").strip()
                if not href or href.startswith("#") or href.lower().startswith(("mailto:", "tel:", "javascript:")):
                    continue
                target = normalize_url(resolve(p.final_url, href))
                if not target.startswith(("http://", "https://")):
                    continue
                rel = a.get("rel")
                rel_str = " ".join(rel).lower() if isinstance(rel, list) else str(rel or "").lower()
                if same_site(target, ctx.base_url):
                    internal_targets[target].add(p.final_url)
                    anchor_total += 1
                    text = clean(a.get_text(" ", strip=True)).lower()
                    if text in _GENERIC_ANCHORS:
                        anchor_generic += 1
                    if "nofollow" in rel_str:
                        nofollow_internal.add(target)
                else:
                    external_targets[target].add(p.final_url)

        out += self._broken_internal(ctx, internal_targets, status_by_url)
        out += self._broken_external(ctx, external_targets)
        out += self._orphans(ctx, internal_targets)
        out += self._deep_pages(ctx)
        out += self._nofollow(nofollow_internal)
        out += self._generic_anchors(anchor_total, anchor_generic)
        return out

    def _broken_internal(self, ctx, internal_targets, status_by_url) -> list[Finding]:
        broken = []
        checked_extra = 0
        for target, sources in internal_targets.items():
            status = status_by_url.get(target)
            if status is None:
                if checked_extra >= 50:
                    continue
                checked_extra += 1
                status = ctx.http.status_of(target, ctx.resource_status)
            if status == 0 or status >= 400:
                broken.append((target, status, sources))
        if not broken:
            return []
        detail = "; ".join(
            f"{t} → {s or 'netwerkfout'} (o.a. vanaf {next(iter(src))})" for t, s, src in broken[:3]
        )
        return [Finding(
            code="LINK_BROKEN_INTERNAL", priority=Priority.P1, category=self.category,
            title="Kapotte interne links",
            description=(
                f"{pages_label(len(broken))} interne links wijzen naar niet-werkende URL's (4xx/5xx). Kapotte "
                f"links frustreren bezoekers en verspillen crawlbudget. Voorbeelden: {detail}."
            ),
            recommendation="Herstel de links naar de juiste URL of verwijder ze; zet waar nodig een 301-redirect.",
            impact=4, effort=2, urls=[t for t, _, _ in broken],
        )]

    def _broken_external(self, ctx, external_targets) -> list[Finding]:
        if not ctx.config.check_external_links:
            return []
        sample = list(external_targets.keys())[: ctx.config.external_link_sample]
        broken = []
        for target in sample:
            status = ctx.http.status_of(target, ctx.resource_status)
            if status in _BLOCK_STATUSES:
                continue  # blokkade, geen kapotte link
            if status == 0 or status in (404, 410) or status >= 500:
                broken.append((target, status))
        if not broken:
            return []
        return [Finding(
            code="LINK_BROKEN_EXTERNAL", priority=Priority.P2, category=self.category,
            title="Kapotte externe links",
            description=(
                f"{pages_label(len(broken))} externe links (van een steekproef van {len(sample)}) geven 404/410 of "
                "een serverfout. Dode uitgaande links verminderen de gebruikerservaring en betrouwbaarheid. "
                + "Voorbeelden: " + ", ".join(f"{t} → {s or 'netwerkfout'}" for t, s in broken[:3]) + "."
            ),
            recommendation="Werk de links bij naar een actuele bron of verwijder ze.",
            impact=2, effort=2, urls=[t for t, _ in broken],
        )]

    def _orphans(self, ctx, internal_targets) -> list[Finding]:
        if not ctx.sitemap_urls:
            return []
        # Vergelijk trailing-slash-ongevoelig: sitemaps gebruiken vaak wél een
        # trailing slash en menu-links niet (of andersom).
        linked = {slash_key(t) for t in internal_targets}
        home = slash_key(ctx.base_url + "/")
        orphans = []
        for u in ctx.sitemap_urls:
            key = slash_key(u)
            if key == home:
                continue
            if key not in linked:
                orphans.append(u)
        if not orphans:
            return []
        return [Finding(
            code="ORPHAN_PAGES", priority=Priority.P2, category=self.category,
            title="Weespagina's (niet intern gelinkt)",
            description=(
                f"{pages_label(len(orphans))} staan wel in de sitemap maar worden door geen enkele gecrawlde "
                f"pagina intern gelinkt. Zulke 'weespagina's' zijn moeilijk vindbaar en krijgen weinig "
                f"linkwaarde. Voorbeelden: {examples(orphans)}."
            ),
            recommendation="Link naar deze pagina's vanuit relevante menu's, categorieën of gerelateerde content.",
            impact=3, effort=2, urls=orphans,
        )]

    def _deep_pages(self, ctx) -> list[Finding]:
        deep = [p.final_url for p in ctx.html_pages if p.depth >= 5]
        if not deep:
            return []
        return [Finding(
            code="DEEP_PAGES", priority=Priority.P3, category=self.category,
            title="Pagina's diep weggestopt",
            description=(
                f"{pages_label(len(deep))} liggen op 5 of meer klikken van de homepage. Diepe pagina's worden "
                f"minder vaak gecrawld en gezien als minder belangrijk. Voorbeelden: {examples(deep)}."
            ),
            recommendation="Verklein de klikafstand tot belangrijke pagina's via menu's, categorieën of interne "
                           "links (streef naar max 3 klikken).",
            impact=2, effort=3, urls=deep,
        )]

    def _nofollow(self, nofollow_internal) -> list[Finding]:
        if not nofollow_internal:
            return []
        urls = sorted(nofollow_internal)
        return [Finding(
            code="NOFOLLOW_INTERNAL", priority=Priority.P3, category=self.category,
            title="Interne links met nofollow",
            description=(
                f"{pages_label(len(urls))} interne links hebben rel=\"nofollow\". Daarmee blokkeer je onnodig de "
                f"doorstroom van linkwaarde binnen je eigen site. Voorbeelden: {examples(urls)}."
            ),
            recommendation="Verwijder nofollow van interne links (bewaar nofollow voor onbetrouwbare externe links).",
            impact=1, effort=2, urls=urls,
        )]

    def _generic_anchors(self, total, generic) -> list[Finding]:
        if total < 10 or generic == 0:
            return []
        frac = generic / total
        if frac < 0.30:
            return []
        return [Finding(
            code="GENERIC_ANCHORS", priority=Priority.P3, category=self.category,
            title="Veel nietszeggende ankerteksten",
            description=(
                f"{generic} van {total} interne links ({frac:.0%}) gebruiken generieke ankertekst zoals 'klik "
                "hier' of 'lees meer'. Beschrijvende ankertekst helpt zoekmachines de doelpagina te begrijpen."
            ),
            recommendation="Gebruik ankertekst die de doelpagina beschrijft (bijv. 'bekijk onze blauwe widgets' "
                           "in plaats van 'klik hier').",
            impact=2, effort=2, urls=[],
        )]
