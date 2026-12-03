"""Afbeeldingen-checks: alt-teksten, kapotte/grote afbeeldingen, formaat, lazy-loading."""
from __future__ import annotations

from urllib.parse import urlsplit

from ..models import Finding, FixTarget, FixType, Priority
from ..urlutils import host_of, resolve, strip_www
from .base import Check
from ._util import examples, pages_label


def _base_domain(host: str) -> str:
    """Grof basisdomein: laatste twee labels (voor same-site-media-vergelijking)."""
    host = strip_www(host.lower())
    parts = host.split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


class ImageChecks(Check):
    name = "Afbeeldingen"
    category = "afbeeldingen"

    def run(self, ctx) -> list[Finding]:
        out: list[Finding] = []
        site_domain = _base_domain(host_of(ctx.base_url))

        alt_targets: list[FixTarget] = []
        alt_urls: set[str] = set()
        seen_alt: set[tuple[str, str]] = set()
        unique_srcs: list[str] = []
        seen_src: set[str] = set()
        total_imgs = 0
        old_format = 0
        modern_format = 0
        lazy_bad = []

        for p in ctx.html_pages:
            soup = p.soup
            if soup is None:
                continue
            imgs = soup.find_all("img")
            page_imgs = 0
            page_lazy = 0
            for img in imgs:
                if self._is_pixel(img):
                    continue
                src = (img.get("src") or img.get("data-src") or "").strip()
                if not src:
                    continue
                abs_src = resolve(p.final_url, src)
                total_imgs += 1
                page_imgs += 1
                if (img.get("loading") or "").lower() == "lazy":
                    page_lazy += 1

                ext = self._ext(abs_src)
                if ext in ("jpg", "jpeg", "png"):
                    old_format += 1
                elif ext in ("webp", "avif"):
                    modern_format += 1

                if abs_src not in seen_src:
                    seen_src.add(abs_src)
                    unique_srcs.append(abs_src)

                # alt-check
                if self._alt_missing(img) and self._same_site_media(abs_src, site_domain):
                    key = (p.final_url, abs_src)
                    if key not in seen_alt:
                        seen_alt.add(key)
                        alt_urls.add(p.final_url)
                        alt_targets.append(FixTarget(url=p.final_url, media_src=abs_src, current=""))

            if page_imgs >= 8 and page_lazy / page_imgs < 0.25:
                lazy_bad.append(p.final_url)

        if alt_targets:
            out.append(Finding(
                code="IMG_ALT_MISSING", priority=Priority.P2, category=self.category,
                title="Afbeeldingen zonder alt-tekst",
                description=(
                    f"{len(alt_targets)} afbeelding(en) op {pages_label(len(alt_urls))} missen een alt-tekst. "
                    "Alt-tekst is belangrijk voor toegankelijkheid (schermlezers) en voor vindbaarheid in "
                    f"Google Afbeeldingen. Voorbeelden: {examples(sorted(alt_urls))}."
                ),
                recommendation="Geef elke inhoudelijke afbeelding een beschrijvende alt-tekst. Puur decoratieve "
                               "afbeeldingen krijgen een lege alt (alt=\"\").",
                impact=3, effort=2, fix_type=FixType.ALT_TEXT,
                urls=sorted(alt_urls), targets=alt_targets,
            ))

        out += self._broken_and_large(ctx, unique_srcs)

        if total_imgs >= 10 and modern_format == 0 and old_format / max(total_imgs, 1) > 0.5:
            out.append(Finding(
                code="IMG_OLD_FORMAT", priority=Priority.P3, category=self.category,
                title="Geen moderne afbeeldingsformaten",
                description=(
                    f"Meer dan de helft van de {total_imgs} afbeeldingen is JPG/PNG en er is geen enkele WebP of "
                    "AVIF. Moderne formaten zijn vaak 25–50% kleiner bij gelijke kwaliteit, wat de laadtijd "
                    "verbetert."
                ),
                recommendation="Serveer afbeeldingen als WebP/AVIF (in WordPress via een plugin zoals een "
                               "afbeeldingsoptimalisatie- of caching-plugin).",
                impact=2, effort=2, urls=[ctx.base_url],
            ))

        if lazy_bad:
            out.append(Finding(
                code="IMG_LAZY_MISSING", priority=Priority.P3, category=self.category,
                title="Afbeeldingen zonder lazy-loading",
                description=(
                    f"{pages_label(len(lazy_bad))} met veel afbeeldingen laden weinig ervan 'lazy' (loading=lazy). "
                    f"Lazy-loading versnelt de eerste weergave. Voorbeelden: {examples(lazy_bad)}."
                ),
                recommendation="Voeg loading=\"lazy\" toe aan afbeeldingen onder de vouw (moderne WordPress-versies "
                               "doen dit standaard; controleer thema/page-builders).",
                impact=2, effort=2, urls=lazy_bad,
            ))
        return out

    def _broken_and_large(self, ctx, unique_srcs) -> list[Finding]:
        sample = unique_srcs[: ctx.config.image_sample]
        broken, large = [], []
        for src in sample:
            status = ctx.http.status_of(src, ctx.resource_status)
            if status == 0 or status >= 400:
                broken.append((src, status))
                continue
            # grootte alleen bepalen als de HEAD een content-length gaf
            size = self._content_length(ctx, src)
            if size is not None and size > 300 * 1024:
                large.append((src, size))
        out = []
        if broken:
            out.append(Finding(
                code="IMG_BROKEN", priority=Priority.P1, category=self.category,
                title="Kapotte afbeeldingen",
                description=(
                    f"{pages_label(len(broken))} afbeeldingen (van een steekproef van {len(sample)}) geven geen "
                    "geldige 200-status. Kapotte afbeeldingen ogen onprofessioneel en kosten vertrouwen. "
                    + "Voorbeelden: " + ", ".join(f"{s} → {st or 'netwerkfout'}" for s, st in broken[:3]) + "."
                ),
                recommendation="Herstel of vervang de ontbrekende afbeeldingen, of verwijder de verwijzing.",
                impact=3, effort=2, urls=[s for s, _ in broken],
            ))
        if large:
            out.append(Finding(
                code="IMG_TOO_LARGE", priority=Priority.P2, category=self.category,
                title="Te grote afbeeldingsbestanden",
                description=(
                    f"{pages_label(len(large))} afbeeldingen zijn groter dan 300 KB. Grote bestanden vertragen de "
                    "pagina, vooral op mobiel. "
                    + "Voorbeelden: " + ", ".join(f"{s} ({sz // 1024} KB)" for s, sz in large[:3]) + "."
                ),
                recommendation="Comprimeer en schaal afbeeldingen naar de weergavegrootte; serveer WebP/AVIF.",
                impact=3, effort=2, urls=[s for s, _ in large],
            ))
        return out

    def _content_length(self, ctx, src):
        resp = ctx.http.head(src)
        if resp is None:
            return None
        cl = resp.headers.get("content-length") or resp.headers.get("Content-Length")
        try:
            return int(cl) if cl is not None else None
        except (TypeError, ValueError):
            return None

    def _is_pixel(self, img) -> bool:
        for dim in ("width", "height"):
            v = (img.get(dim) or "").strip()
            if v.isdigit() and int(v) <= 2:
                return True
        if "pixel" in (img.get("src") or "").lower():
            return True
        return False

    def _alt_missing(self, img) -> bool:
        # Decoratieve afbeeldingen uitzonderen.
        if (img.get("role") or "").lower() == "presentation":
            return False
        if (img.get("aria-hidden") or "").lower() == "true":
            return False
        alt = img.get("alt")
        if alt is None:
            return True
        return alt.strip() == ""

    def _same_site_media(self, abs_src: str, site_domain: str) -> bool:
        try:
            host = host_of(abs_src)
        except Exception:
            return False
        if not host:  # relatief opgelost, zou niet moeten
            return True
        return _base_domain(host) == site_domain

    def _ext(self, url: str) -> str:
        path = urlsplit(url).path.lower()
        dot = path.rfind(".")
        return path[dot + 1:] if dot != -1 else ""
