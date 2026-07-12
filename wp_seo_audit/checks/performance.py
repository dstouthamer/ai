"""Performance-indicatoren (lichtgewicht; geen volledige Core Web Vitals)."""
from __future__ import annotations

from statistics import median

from ..models import Finding, Priority
from .base import Check
from ._util import examples, pages_label


class PerformanceChecks(Check):
    name = "Performance-indicatoren"
    category = "performance"

    def run(self, ctx) -> list[Finding]:
        pages = ctx.html_pages
        if not pages:
            return []
        out: list[Finding] = []

        times = [p.fetch_time_ms for p in pages if p.fetch_time_ms]
        if times:
            med = median(times)
            slow_share = sum(1 for t in times if t > 2500) / len(times)
            if med > 1500 or slow_share >= 0.25:
                slowest = sorted(pages, key=lambda p: p.fetch_time_ms, reverse=True)[:3]
                out.append(Finding(
                    code="SLOW_RESPONSE", priority=Priority.P1, category=self.category,
                    title="Trage serverresponstijd",
                    description=(
                        f"De mediane serverresponstijd is {med:.0f} ms en {slow_share:.0%} van de pagina's doet er "
                        "meer dan 2,5 s over. Dit is de tijd tot de server begint te antwoorden (TTFB-achtig), "
                        "geen volledige Core Web Vitals-meting, maar wél een sterke indicatie van een traag "
                        "backend/hosting. "
                        + "Traagste: " + ", ".join(f"{p.final_url} ({p.fetch_time_ms:.0f} ms)" for p in slowest) + "."
                    ),
                    recommendation="Zet server-side caching aan (bijv. een caching-plugin + object cache), overweeg "
                                   "betere hosting of een CDN, en meet de echte Core Web Vitals met PageSpeed "
                                   "Insights.",
                    impact=4, effort=3, urls=[p.final_url for p in slowest],
                ))

        # Compressie.
        uncompressed = [
            p.final_url for p in pages
            if not any(enc in (p.headers.get("content-encoding") or "").lower()
                       for enc in ("gzip", "br", "zstd", "deflate"))
        ]
        if uncompressed:
            out.append(Finding(
                code="COMPRESSION_MISSING", priority=Priority.P2, category=self.category,
                title="HTML wordt niet gecomprimeerd",
                description=(
                    f"{pages_label(len(uncompressed))} worden zonder compressie (gzip/brotli) geserveerd. "
                    f"Compressie verkleint de overdracht flink en versnelt het laden. "
                    f"Voorbeelden: {examples(uncompressed)}."
                ),
                recommendation="Zet gzip- of Brotli-compressie aan op de webserver (of via een caching-plugin/CDN).",
                impact=3, effort=2, urls=uncompressed,
            ))

        # Grote HTML.
        large = [p.final_url for p in pages if p.size_bytes > 300 * 1024]
        if large:
            out.append(Finding(
                code="HTML_TOO_LARGE", priority=Priority.P3, category=self.category,
                title="Grote HTML-documenten",
                description=(
                    f"{pages_label(len(large))} leveren meer dan 300 KB aan HTML. Zware documenten laden trager en "
                    f"kosten meer verwerkingstijd in de browser. Voorbeelden: {examples(large)}."
                ),
                recommendation="Beperk inline content en overbodige markup; laad zware onderdelen indien mogelijk "
                               "pas bij scrollen.",
                impact=2, effort=3, urls=large,
            ))

        # Veel assets.
        heavy = []
        for p in pages:
            soup = p.soup
            if soup is None:
                continue
            scripts = len(soup.find_all("script", src=True))
            stylesheets = sum(
                1 for l in soup.find_all("link")
                if "stylesheet" in (" ".join(l.get("rel")) if isinstance(l.get("rel"), list) else str(l.get("rel") or "")).lower()
            )
            if scripts > 30 or stylesheets > 15:
                heavy.append((p.final_url, scripts, stylesheets))
        if heavy:
            out.append(Finding(
                code="TOO_MANY_ASSETS", priority=Priority.P3, category=self.category,
                title="Veel losse scripts/stylesheets",
                description=(
                    f"{pages_label(len(heavy))} laden opvallend veel losse bestanden (>30 scripts of >15 "
                    "stylesheets). Elk bestand is een extra verzoek dat het laden vertraagt. "
                    + "Voorbeelden: " + ", ".join(f"{u} ({s} scripts, {c} css)" for u, s, c in heavy[:3]) + "."
                ),
                recommendation="Combineer en minify assets en verwijder ongebruikte plugins/scripts (een "
                               "optimalisatieplugin helpt hierbij).",
                impact=2, effort=3, urls=[u for u, _, _ in heavy],
            ))

        # Cache-headers.
        no_validators = [
            p.final_url for p in pages
            if not (p.headers.get("etag") or p.headers.get("last-modified"))
        ]
        if no_validators:
            out.append(Finding(
                code="CACHE_HEADERS_MISSING", priority=Priority.P3, category=self.category,
                title="Geen cache-validatie-headers op HTML",
                description=(
                    f"{pages_label(len(no_validators))} sturen geen ETag of Last-Modified mee. Voor dynamische "
                    "WordPress-pagina's is dat niet per se fout — het is vooral relevant als je HTML via een "
                    "cache/CDN serveert, waar deze headers efficiënte hervalidatie mogelijk maken. Voorbeelden: "
                    f"{examples(no_validators)}."
                ),
                recommendation="Als je HTML cachet (caching-plugin of CDN): configureer dat er een ETag of "
                               "Last-Modified wordt meegestuurd. Zonder full-page caching is dit minder belangrijk.",
                impact=1, effort=2, urls=no_validators,
            ))
        return out
