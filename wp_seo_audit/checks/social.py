"""Social-sharing-checks: Open Graph en Twitter Cards."""
from __future__ import annotations

from ..models import Finding, Priority
from .base import Check
from ._util import examples, pages_label


class SocialChecks(Check):
    name = "Social sharing"
    category = "social"

    def run(self, ctx) -> list[Finding]:
        og_missing, og_image_missing, twitter_missing = [], [], []
        for p in ctx.html_pages:
            soup = p.soup
            if soup is None:
                continue
            og_title = soup.find("meta", attrs={"property": "og:title"})
            og_desc = soup.find("meta", attrs={"property": "og:description"})
            og_image = soup.find("meta", attrs={"property": "og:image"})
            twitter = soup.find("meta", attrs={"name": "twitter:card"})

            has_og = bool(og_title or og_desc or og_image)
            if not has_og:
                og_missing.append(p.final_url)
            else:
                if og_title and not og_image:
                    og_image_missing.append(p.final_url)
                if not twitter:
                    twitter_missing.append(p.final_url)

        out = []
        if og_missing:
            out.append(Finding(
                code="OG_MISSING", priority=Priority.P2, category=self.category,
                title="Open Graph-tags ontbreken",
                description=(
                    f"{pages_label(len(og_missing))} hebben geen Open Graph-tags (og:title/description/image). Bij "
                    "het delen op sociale media en in chats ziet de preview er dan onaantrekkelijk of leeg uit. "
                    f"Voorbeelden: {examples(og_missing)}."
                ),
                recommendation="Voeg og:title, og:description en og:image toe (SEO-plugins genereren deze "
                               "automatisch).",
                impact=3, effort=2, urls=og_missing,
            ))
        if og_image_missing:
            out.append(Finding(
                code="OG_IMAGE_MISSING", priority=Priority.P2, category=self.category,
                title="Open Graph-afbeelding ontbreekt",
                description=(
                    f"{pages_label(len(og_image_missing))} hebben wel OG-tags maar geen og:image. Zonder afbeelding "
                    f"vallen gedeelde links veel minder op. Voorbeelden: {examples(og_image_missing)}."
                ),
                recommendation="Stel per pagina een og:image in (aanbevolen 1200×630 px).",
                impact=2, effort=2, urls=og_image_missing,
            ))
        if twitter_missing:
            out.append(Finding(
                code="TWITTER_CARD_MISSING", priority=Priority.P3, category=self.category,
                title="Twitter Card ontbreekt",
                description=(
                    f"{pages_label(len(twitter_missing))} met OG-tags missen een twitter:card. Daardoor tonen "
                    f"links op X/Twitter geen rijke preview. Voorbeelden: {examples(twitter_missing)}."
                ),
                recommendation="Voeg <meta name=\"twitter:card\" content=\"summary_large_image\"> toe (OG-tags "
                               "worden dan hergebruikt).",
                impact=1, effort=1, urls=twitter_missing,
            ))
        return out
