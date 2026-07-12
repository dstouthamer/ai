"""Content-checks: dunne content, duplicaat-content en placeholder-tekst."""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from urllib.parse import urlsplit

from ..models import Finding, Priority
from ..site_type import profile
from .base import Check
from ._util import examples, pages_label, visible_text, word_count

# Padfragmenten van functionele pagina's die geen 'inhoudspagina' zijn en dus
# niet als dunne content mogen tellen.
_FUNCTIONAL = frozenset({
    "contact", "login", "inloggen", "account", "mijn-account", "cart", "winkelmand",
    "winkelwagen", "checkout", "afrekenen", "kassa", "bedankt", "bedankt-pagina",
    "privacy", "privacybeleid", "algemene-voorwaarden", "voorwaarden", "cookies",
    "disclaimer", "zoeken", "search", "404", "wachtwoord", "registreren",
})

_PLACEHOLDERS = [
    "lorem ipsum", "hello world", "hallo wereld", "voorbeeldpagina", "sample page",
    "dit is een voorbeeld", "your text here", "vul hier je tekst",
]


class ContentChecks(Check):
    name = "Content-kwaliteit"
    category = "content"

    def run(self, ctx) -> list[Finding]:
        out: list[Finding] = []
        prof = profile(ctx.site_type.site_type)
        threshold = prof.thin_content_words

        # Zichtbare tekst één keer per pagina berekenen.
        texts: dict[str, tuple[object, str, int]] = {}
        for p in ctx.html_pages:
            text = visible_text(p)
            texts[p.final_url] = (p, text, word_count(text))

        out += self._thin(ctx, texts, threshold)
        out += self._duplicates(texts)
        out += self._placeholders(texts)
        return out

    def _thin(self, ctx, texts, threshold) -> list[Finding]:
        thin = []
        for url, (p, text, words) in texts.items():
            path = urlsplit(p.final_url).path.strip("/").lower()
            if not path:  # homepage (leeg pad) — nooit als dunne content tellen
                continue
            # Vergelijk op hele pad-segmenten, niet op substring: '/contact' is
            # functioneel, maar '/diensten-voor-contactcenters' is echte content.
            segments = set(path.split("/"))
            if segments & _FUNCTIONAL:
                continue
            if words < threshold:
                thin.append((p.final_url, words))
        if not thin:
            return []
        thin.sort(key=lambda x: x[1])
        return [Finding(
            code="THIN_CONTENT", priority=Priority.P2, category=self.category,
            title="Dunne content (weinig tekst)",
            description=(
                f"{pages_label(len(thin))} hebben minder dan {threshold} woorden zichtbare tekst (drempel "
                f"afgestemd op sitetype '{ctx.site_type.site_type.value}'). Dunne pagina's ranken zelden goed en "
                f"kunnen als lage kwaliteit worden gezien. "
                + "Voorbeelden: " + ", ".join(f"{u} ({w} woorden)" for u, w in thin[:3]) + "."
            ),
            recommendation="Breid de belangrijkste pagina's uit met waardevolle, unieke inhoud, of voeg dunne "
                           "pagina's samen. Puur functionele pagina's mogen kort blijven.",
            impact=3, effort=3, urls=[u for u, _ in thin],
        )]

    def _duplicates(self, texts) -> list[Finding]:
        by_hash: dict[str, list[str]] = defaultdict(list)
        for url, (p, text, words) in texts.items():
            if words < 200:
                continue
            norm = re.sub(r"\s+", " ", text.lower()).strip()
            h = hashlib.sha1(norm.encode("utf-8")).hexdigest()
            by_hash[h].append(p.final_url)
        dup_urls = []
        groups = 0
        for h, urls in by_hash.items():
            if len(urls) >= 2:
                groups += 1
                dup_urls.extend(urls)
        if not dup_urls:
            return []
        return [Finding(
            code="DUPLICATE_CONTENT", priority=Priority.P1, category=self.category,
            title="Identieke content op meerdere pagina's",
            description=(
                f"Er zijn {groups} groep(en) pagina's met exact dezelfde zichtbare tekst ({pages_label(len(dup_urls))} "
                f"in totaal). Duplicaat-content laat zoekmachines kiezen welke versie ze tonen — meestal niet de "
                f"versie die jij wilt. Voorbeelden: {examples(dup_urls)}."
            ),
            recommendation="Maak de content uniek, of kies één canonieke versie en verwijs de andere met een "
                           "canonical of 301-redirect.",
            impact=4, effort=3, urls=dup_urls,
        )]

    def _placeholders(self, texts) -> list[Finding]:
        hits = []
        for url, (p, text, words) in texts.items():
            low = text.lower()
            if any(ph in low for ph in _PLACEHOLDERS):
                hits.append(p.final_url)
        if not hits:
            return []
        return [Finding(
            code="PLACEHOLDER_CONTENT", priority=Priority.P1, category=self.category,
            title="Placeholder-/voorbeeldtekst gevonden",
            description=(
                f"{pages_label(len(hits))} bevatten placeholder-tekst (zoals 'lorem ipsum' of een "
                f"WordPress-voorbeeldpagina). Dat oogt onafgemaakt en schaadt vertrouwen én ranking. "
                f"Voorbeelden: {examples(hits)}."
            ),
            recommendation="Vervang placeholder-tekst door echte, relevante inhoud of verwijder de pagina.",
            impact=3, effort=2, urls=hits,
        )]
