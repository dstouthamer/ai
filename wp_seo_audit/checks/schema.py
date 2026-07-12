"""Structured-data-checks: JSON-LD-geldigheid en verwachte schematypen."""
from __future__ import annotations

import json
from urllib.parse import urlsplit

from ..models import Finding, Priority
from ..site_type import profile
from ..models import SiteType
from .base import Check
from ._util import examples, pages_label

_LOCAL_TYPES = {
    "localbusiness", "restaurant", "store", "dentist", "hairsalon", "autorepair",
    "plumber", "electrician", "lawyer", "medicalclinic", "cafe", "bar", "bakery",
    "professionalservice", "homeandconstructionbusiness", "legalservice",
}


class SchemaChecks(Check):
    name = "Structured data"
    category = "structured-data"

    def run(self, ctx) -> list[Finding]:
        out: list[Finding] = []
        prof = profile(ctx.site_type.site_type)

        all_types: set[str] = set()
        invalid_pages: list[str] = []
        pages_with_schema = 0
        product_pages: list[str] = []
        product_pages_with_product: list[str] = []
        local_objects: list[tuple[str, dict]] = []
        max_depth = 0
        has_microdata = False  # itemscope/itemtype (microdata) of typeof (RDFa)

        for p in ctx.html_pages:
            max_depth = max(max_depth, p.depth)
            soup = p.soup
            if soup is None:
                continue
            if not has_microdata and self._has_microdata(soup):
                has_microdata = True
            page_types: set[str] = set()
            page_objs: list = []
            had_any = False
            for tag in soup.find_all("script", attrs={"type": lambda v: v and "ld+json" in v.lower()}):
                raw = tag.string or tag.get_text()
                if not raw or not raw.strip():
                    continue
                had_any = True
                try:
                    data = json.loads(raw)
                except (json.JSONDecodeError, ValueError):
                    invalid_pages.append(p.final_url)
                    continue
                self._collect_types(data, page_types)
                self._collect_objects(data, page_objs)
            if page_types:
                pages_with_schema += 1
                all_types |= page_types

            # productpagina-herkenning
            path = urlsplit(p.final_url).path.lower()
            is_product = any(s in path for s in ("/product", "/shop", "/winkel", "/producten"))
            if is_product:
                product_pages.append(p.final_url)
                if "product" in page_types:
                    product_pages_with_product.append(p.final_url)

            # LocalBusiness-objecten bewaren voor volledigheidscheck
            for obj in page_objs:
                t = obj.get("@type")
                types = [t] if isinstance(t, str) else (t if isinstance(t, list) else [])
                if any(isinstance(x, str) and (x.lower() in _LOCAL_TYPES or "localbusiness" in x.lower()) for x in types):
                    local_objects.append((p.final_url, obj))

        if invalid_pages:
            out.append(Finding(
                code="SCHEMA_JSON_INVALID", priority=Priority.P1, category=self.category,
                title="Ongeldige JSON-LD (structured data)",
                description=(
                    f"{pages_label(len(invalid_pages))} bevatten JSON-LD die niet parsebaar is. Ongeldige "
                    f"structured data wordt door Google genegeerd of geeft fouten in Search Console. "
                    f"Voorbeelden: {examples(invalid_pages)}."
                ),
                recommendation="Corrigeer de JSON-syntax (test met de Rich Results Test van Google).",
                impact=3, effort=2, urls=invalid_pages,
            ))

        if pages_with_schema == 0 and not invalid_pages and not has_microdata:
            out.append(Finding(
                code="SCHEMA_MISSING", priority=Priority.P2, category=self.category,
                title="Geen JSON-LD structured data gevonden",
                description="De site bevat nergens JSON-LD (en ook geen microdata of RDFa). Structured data helpt "
                            "Google je content te begrijpen en maakt rijke zoekresultaten (sterren, prijzen, FAQ's) "
                            "mogelijk. JSON-LD is de door Google aanbevolen vorm.",
                recommendation="Voeg relevante schema.org-markup als JSON-LD toe (SEO-plugins als Yoast/Rank Math "
                               "genereren automatisch basis-schema).",
                impact=3, effort=2, urls=[ctx.base_url],
            ))

        # Verwachte typen per sitetype.
        out += self._expected_types(ctx, prof, all_types, product_pages, product_pages_with_product)

        # Breadcrumbs.
        if len(ctx.html_pages) > 20 and max_depth >= 3 and not self._has_type(all_types, "breadcrumblist"):
            out.append(Finding(
                code="SCHEMA_BREADCRUMBS_MISSING", priority=Priority.P3, category=self.category,
                title="Geen BreadcrumbList-schema",
                description="De site heeft veel pagina's en meerdere niveaus, maar nergens BreadcrumbList-schema. "
                            "Kruimelpaden in de zoekresultaten verbeteren de navigatie en doorklikratio.",
                recommendation="Voeg BreadcrumbList-schema toe (veel SEO-plugins en thema's ondersteunen dit).",
                impact=2, effort=2, urls=[ctx.base_url],
            ))

        # LocalBusiness-volledigheid.
        if ctx.site_type.site_type == SiteType.LOCAL and local_objects:
            out += self._localbusiness_complete(ctx, prof, local_objects)
        return out

    def _expected_types(self, ctx, prof, all_types, product_pages, product_pages_with_product) -> list[Finding]:
        expected = prof.expected_schema
        if not expected:
            return []
        missing = {}
        for schema_type, why in expected.items():
            st = schema_type.lower()
            if st == "product":
                # Alleen melden als er productpagina's zijn zonder Product-schema.
                if product_pages and len(product_pages_with_product) < len(product_pages):
                    missing[schema_type] = why
            elif st == "localbusiness":
                # Elk LocalBusiness-subtype (Dentist, Restaurant, …) telt als aanwezig.
                if not any(t in _LOCAL_TYPES or "localbusiness" in t for t in all_types):
                    missing[schema_type] = why
            elif not self._has_type(all_types, st):
                missing[schema_type] = why
        if not missing:
            return []
        prio = prof.priority_boost.get("SCHEMA_TYPE_EXPECTED", Priority.P2)
        lines = "; ".join(f"{t}: {why}" for t, why in missing.items())
        return [Finding(
            code="SCHEMA_TYPE_EXPECTED", priority=prio, category=self.category,
            title=f"Verwachte structured data ontbreekt ({', '.join(missing)})",
            description=(
                f"Voor een {ctx.site_type.site_type.value}-site verwachten we bepaalde schematypen die nu "
                f"ontbreken. {lines}"
            ),
            recommendation="Voeg de genoemde schema.org-typen toe op de relevante pagina's voor rijkere "
                           "zoekresultaten.",
            impact=3, effort=3, urls=product_pages[:20] or [ctx.base_url],
        )]

    def _localbusiness_complete(self, ctx, prof, local_objects) -> list[Finding]:
        incomplete = []
        for url, obj in local_objects:
            has_address = "address" in obj
            has_phone = "telephone" in obj or "telephone" in {k.lower() for k in obj}
            has_hours = "openinghours" in {k.lower() for k in obj} or "openinghoursspecification" in {k.lower() for k in obj}
            if not (has_address and has_phone and has_hours):
                missing = []
                if not has_address: missing.append("adres")
                if not has_phone: missing.append("telefoonnummer")
                if not has_hours: missing.append("openingstijden")
                incomplete.append((url, missing))
        if not incomplete:
            return []
        prio = prof.priority_boost.get("SCHEMA_LOCALBUSINESS_INCOMPLETE", Priority.P1)
        return [Finding(
            code="SCHEMA_LOCALBUSINESS_INCOMPLETE", priority=prio, category=self.category,
            title="LocalBusiness-schema onvolledig",
            description=(
                f"{pages_label(len(incomplete))} met LocalBusiness-schema missen essentiële velden. Voor lokale "
                "SEO en Google Maps zijn adres, telefoonnummer en openingstijden cruciaal. "
                + "Voorbeelden: " + "; ".join(f"{u} (mist {', '.join(m)})" for u, m in incomplete[:3]) + "."
            ),
            recommendation="Vul in het LocalBusiness-schema minimaal address, telephone en openingHours(Specification) in.",
            impact=4, effort=2, urls=[u for u, _ in incomplete],
        )]

    def _collect_types(self, node, out: set) -> None:
        if isinstance(node, dict):
            t = node.get("@type")
            if isinstance(t, str):
                out.add(t.lower())
            elif isinstance(t, list):
                for x in t:
                    if isinstance(x, str):
                        out.add(x.lower())
            for v in node.values():
                self._collect_types(v, out)
        elif isinstance(node, list):
            for x in node:
                self._collect_types(x, out)

    def _collect_objects(self, node, out: list) -> None:
        """Verzamel alle dict-objecten met een @type (ook in @graph/arrays)."""
        if isinstance(node, dict):
            if "@type" in node:
                out.append(node)
            for v in node.values():
                self._collect_objects(v, out)
        elif isinstance(node, list):
            for x in node:
                self._collect_objects(x, out)

    def _has_type(self, all_types: set, wanted: str) -> bool:
        wanted = wanted.lower()
        return any(wanted == t or wanted in t for t in all_types)

    def _has_microdata(self, soup) -> bool:
        """Detecteer microdata (itemscope/itemtype) of RDFa (typeof/vocab)."""
        try:
            if soup.find(attrs={"itemscope": True}) is not None:
                return True
            if soup.find(attrs={"itemtype": True}) is not None:
                return True
            if soup.find(attrs={"typeof": True}) is not None:
                return True
        except Exception:
            return False
        return False
