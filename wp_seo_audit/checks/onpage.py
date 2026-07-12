"""On-page checks: titels, meta-descriptions, koppen en URL-vriendelijkheid."""
from __future__ import annotations

from collections import defaultdict

from ..models import Finding, FixTarget, FixType, Priority
from ..urlutils import host_of
from .base import Check
from ._util import clean, examples, get_canonicals, get_h1s, get_meta_description, get_title, pages_label

# Lengtenormen (tekens).
TITLE_MIN, TITLE_MAX = 30, 60
DESC_MIN, DESC_MAX = 70, 160


class OnPageChecks(Check):
    name = "Titels, descriptions en koppen"
    category = "on-page"

    def run(self, ctx) -> list[Finding]:
        findings: list[Finding] = []
        pages = ctx.html_pages

        findings += self._titles(pages)
        findings += self._descriptions(pages)
        findings += self._headings(pages)
        findings += self._urls(pages)
        return findings

    # ---------------- titels ----------------

    def _titles(self, pages) -> list[Finding]:
        out: list[Finding] = []
        missing, too_long, too_short = [], [], []
        for p in pages:
            title = get_title(p)
            if title is None or title == "":
                missing.append(p)
            elif len(title) > TITLE_MAX:
                too_long.append((p, title))
            elif len(title) < TITLE_MIN and len(title.split()) < 4:
                too_short.append((p, title))

        if missing:
            out.append(Finding(
                code="TITLE_MISSING", priority=Priority.P0, category=self.category,
                title="Paginatitel ontbreekt",
                description=(
                    f"{pages_label(len(missing))} hebben geen (of een lege) <title>. De titel is "
                    "het belangrijkste on-page SEO-element en de blauwe, klikbare regel in Google. "
                    f"Voorbeelden: {examples([p.final_url for p in missing])}."
                ),
                recommendation="Geef elke pagina een unieke, beschrijvende titel van 30–60 tekens met het "
                               "belangrijkste zoekwoord vooraan.",
                impact=5, effort=1, fix_type=FixType.SEO_TITLE,
                urls=[p.final_url for p in missing],
                targets=[FixTarget(url=p.final_url, current="") for p in missing],
            ))
        if too_long:
            out.append(Finding(
                code="TITLE_TOO_LONG", priority=Priority.P2, category=self.category,
                title="Paginatitel te lang",
                description=(
                    f"{pages_label(len(too_long))} hebben een titel langer dan {TITLE_MAX} tekens; Google "
                    "kapt die in de zoekresultaten af, waardoor de kernboodschap wegvalt. "
                    f"Voorbeelden: {examples([p.final_url for p, _ in too_long])}."
                ),
                recommendation=f"Kort de titel in tot maximaal {TITLE_MAX} tekens en zet het zoekwoord vooraan.",
                impact=3, effort=1, fix_type=FixType.SEO_TITLE,
                urls=[p.final_url for p, _ in too_long],
                targets=[FixTarget(url=p.final_url, current=t) for p, t in too_long],
            ))
        if too_short:
            out.append(Finding(
                code="TITLE_TOO_SHORT", priority=Priority.P3, category=self.category,
                title="Paginatitel erg kort",
                description=(
                    f"{pages_label(len(too_short))} hebben een korte titel (<{TITLE_MIN} tekens). Je laat "
                    "ruimte liggen om relevante zoekwoorden en context toe te voegen. "
                    f"Voorbeelden: {examples([p.final_url for p, _ in too_short])}."
                ),
                recommendation="Maak de titel beschrijvender (30–60 tekens) met een zoekwoord en de merknaam.",
                impact=2, effort=1, fix_type=FixType.SEO_TITLE,
                urls=[p.final_url for p, _ in too_short],
                targets=[FixTarget(url=p.final_url, current=t) for p, t in too_short],
            ))

        out += self._duplicates(
            pages, get_title, "TITLE_DUPLICATE", Priority.P1, FixType.SEO_TITLE,
            "Dubbele paginatitels",
            "Zoekmachines kunnen pagina's met identieke titels lastig uit elkaar houden, wat "
            "kannibalisatie en verwarrende zoekresultaten veroorzaakt.",
            "Geef elke pagina een unieke titel die de specifieke inhoud beschrijft.",
            impact=4, effort=2,
        )
        return out

    # ---------------- descriptions ----------------

    def _descriptions(self, pages) -> list[Finding]:
        out: list[Finding] = []
        missing, too_long, too_short = [], [], []
        for p in pages:
            desc = get_meta_description(p)
            if desc is None or desc == "":
                missing.append(p)
            elif len(desc) > DESC_MAX:
                too_long.append((p, desc))
            elif len(desc) < DESC_MIN:
                too_short.append((p, desc))

        if missing:
            out.append(Finding(
                code="META_DESC_MISSING", priority=Priority.P1, category=self.category,
                title="Meta description ontbreekt",
                description=(
                    f"{pages_label(len(missing))} hebben geen meta description. Google vult dan zelf een "
                    "fragment in, meestal minder wervend dan een zelfgeschreven tekst. Dit beïnvloedt je "
                    f"doorklikratio (CTR). Voorbeelden: {examples([p.final_url for p in missing])}."
                ),
                recommendation="Schrijf een unieke, wervende meta description van 70–160 tekens met een reden om "
                               "te klikken.",
                impact=4, effort=1, fix_type=FixType.SEO_DESCRIPTION,
                urls=[p.final_url for p in missing],
                targets=[FixTarget(url=p.final_url, current="") for p in missing],
            ))
        if too_long:
            out.append(Finding(
                code="META_DESC_TOO_LONG", priority=Priority.P3, category=self.category,
                title="Meta description te lang",
                description=(
                    f"{pages_label(len(too_long))} hebben een meta description langer dan {DESC_MAX} tekens; "
                    f"Google kapt die af. Voorbeelden: {examples([p.final_url for p, _ in too_long])}."
                ),
                recommendation=f"Kort de description in tot maximaal {DESC_MAX} tekens.",
                impact=2, effort=1, fix_type=FixType.SEO_DESCRIPTION,
                urls=[p.final_url for p, _ in too_long],
                targets=[FixTarget(url=p.final_url, current=d) for p, d in too_long],
            ))
        if too_short:
            out.append(Finding(
                code="META_DESC_TOO_SHORT", priority=Priority.P3, category=self.category,
                title="Meta description erg kort",
                description=(
                    f"{pages_label(len(too_short))} hebben een korte meta description (<{DESC_MIN} tekens). Een "
                    "korte description is geen directe fout, maar je benut de ruimte in de zoekresultaten niet "
                    "en laat kans op een sterkere call-to-action liggen. Voorbeelden: "
                    f"{examples([p.final_url for p, _ in too_short])}."
                ),
                recommendation="Overweeg de description uit te breiden tot 70–160 tekens met een duidelijke reden "
                               "om te klikken.",
                impact=2, effort=1, fix_type=FixType.SEO_DESCRIPTION,
                urls=[p.final_url for p, _ in too_short],
                targets=[FixTarget(url=p.final_url, current=d) for p, d in too_short],
            ))

        out += self._duplicates(
            pages, get_meta_description, "META_DESC_DUPLICATE", Priority.P2, FixType.SEO_DESCRIPTION,
            "Dubbele meta descriptions",
            "Meerdere pagina's delen exact dezelfde meta description, waardoor de zoekresultaten voor "
            "die pagina's inwisselbaar en minder relevant ogen.",
            "Schrijf per pagina een unieke description die de specifieke inhoud samenvat.",
            impact=3, effort=2,
        )
        return out

    def _duplicates(self, pages, getter, code, prio, fix_type, title, desc_core, rec, impact, effort):
        groups: dict[str, list] = defaultdict(list)
        for p in pages:
            val = getter(p)
            if val:  # niet-leeg
                groups[val.strip().lower()].append(p)

        dup_pages, targets = [], []
        n_groups = 0
        for _key, members in groups.items():
            if len(members) < 2:
                continue
            n_groups += 1
            # Eerste pagina van de groep is de 'houder'; de rest krijgt een fix.
            for p in members:
                dup_pages.append(p)
            for p in members[1:]:
                current = getter(p) or ""
                targets.append(FixTarget(url=p.final_url, current=current,
                                         note="Onderdeel van een groep met identieke waarde."))
        if not dup_pages:
            return []
        return [Finding(
            code=code, priority=prio, category=self.category, title=title,
            description=(
                f"{desc_core} Er zijn {n_groups} groep(en) met identieke waarden over "
                f"{pages_label(len(dup_pages))}. Voorbeelden: {examples([p.final_url for p in dup_pages])}."
            ),
            recommendation=rec, impact=impact, effort=effort, fix_type=fix_type,
            urls=[p.final_url for p in dup_pages], targets=targets,
        )]

    # ---------------- koppen ----------------

    def _headings(self, pages) -> list[Finding]:
        out: list[Finding] = []
        no_h1, multi_h1, bad_hierarchy = [], [], []
        for p in pages:
            h1s = get_h1s(p)
            non_empty = [h for h in h1s if h]
            if not non_empty:
                no_h1.append(p)
            elif len(non_empty) > 1:
                multi_h1.append(p)
            if self._has_skipped_level(p):
                bad_hierarchy.append(p)

        if no_h1:
            out.append(Finding(
                code="H1_MISSING", priority=Priority.P1, category=self.category,
                title="H1-kop ontbreekt",
                description=(
                    f"{pages_label(len(no_h1))} hebben geen H1-kop. De H1 vertelt bezoekers en zoekmachines "
                    f"in één zin waar de pagina over gaat. Voorbeelden: {examples([p.final_url for p in no_h1])}."
                ),
                recommendation="Geef elke pagina precies één H1 die het hoofdonderwerp beschrijft.",
                impact=3, effort=2, urls=[p.final_url for p in no_h1],
            ))
        if multi_h1:
            out.append(Finding(
                code="H1_MULTIPLE", priority=Priority.P2, category=self.category,
                title="Meerdere H1-koppen",
                description=(
                    f"{pages_label(len(multi_h1))} hebben meer dan één H1. In HTML5 is dat technisch toegestaan, "
                    "maar één duidelijke H1 per pagina blijft de aanbeveling: het maakt het hoofdonderwerp "
                    f"ondubbelzinnig voor bezoekers en zoekmachines. Voorbeelden: {examples([p.final_url for p in multi_h1])}."
                ),
                recommendation="Overweeg één H1 als hoofdonderwerp te gebruiken en overige koppen als H2 of lager.",
                impact=2, effort=2, urls=[p.final_url for p in multi_h1],
            ))
        if bad_hierarchy:
            out.append(Finding(
                code="HEADING_HIERARCHY", priority=Priority.P3, category=self.category,
                title="Koppenhiërarchie slaat niveaus over",
                description=(
                    f"{pages_label(len(bad_hierarchy))} springen in de koppenstructuur (bijv. van H1 naar H3 "
                    "zonder H2). Een logische hiërarchie helpt toegankelijkheid en begrip van de structuur. "
                    f"Voorbeelden: {examples([p.final_url for p in bad_hierarchy])}."
                ),
                recommendation="Bouw koppen op zonder niveaus over te slaan (H1 → H2 → H3).",
                impact=1, effort=2, urls=[p.final_url for p in bad_hierarchy],
            ))
        return out

    def _has_skipped_level(self, page) -> bool:
        soup = page.soup
        if soup is None:
            return False
        levels = []
        for tag in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
            if clean(tag.get_text()):
                levels.append(int(tag.name[1]))
        prev = 0
        for lvl in levels:
            if prev and lvl > prev + 1:
                return True
            prev = lvl
        return False

    # ---------------- URL-vriendelijkheid ----------------

    def _urls(self, pages) -> list[Finding]:
        from urllib.parse import urlsplit

        bad = []
        for p in pages:
            parts = urlsplit(p.final_url)
            path = parts.path
            reasons = []
            if any(c.isupper() for c in path):
                reasons.append("hoofdletters")
            if "_" in path:
                reasons.append("underscores")
            if len(p.final_url) > 100:
                reasons.append(">100 tekens")
            if parts.query and len(parts.query.split("&")) >= 3:
                reasons.append("veel queryparameters")
            if reasons:
                bad.append(p.final_url)
        if not bad:
            return []
        return [Finding(
            code="URL_UNFRIENDLY", priority=Priority.P3, category=self.category,
            title="Niet-SEO-vriendelijke URL's",
            description=(
                f"{pages_label(len(bad))} hebben URL's met hoofdletters, underscores, veel parameters of een "
                "grote lengte. URL-lengte is geen directe rankingfactor, maar korte, leesbare URL's met "
                "koppeltekens zijn duidelijker voor bezoekers en makkelijker te delen. "
                f"Voorbeelden: {examples(bad)}."
            ),
            recommendation="Gebruik bij voorkeur korte URL's met kleine letters en koppeltekens (-) in plaats van "
                           "underscores; vermijd onnodige parameters. Let op: het wijzigen van een bestaande URL "
                           "vereist een 301-redirect van oud naar nieuw, dus weeg dat af tegen de winst.",
            impact=2, effort=3, urls=bad,
        )]
