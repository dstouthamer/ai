"""Heuristische tekstvoorstellen voor fixbare bevindingen.

Vult `FixTarget.proposed` waar die nog leeg is, op basis van wat er tijdens de
audit al is opgehaald. Geen externe API — puur op de gecrawlde HTML. De
voorstellen zijn een startpunt dat de gebruiker vóór publicatie hoort te
controleren; dat staat ook in `FixTarget.note`.
"""
from __future__ import annotations

import re
from typing import Optional

from bs4 import BeautifulSoup

from .models import AuditResult, FixType, PageData
from .urlutils import normalize_url

_WS = re.compile(r"\s+")
# Maat-suffixen en ruis die we uit bestandsnamen halen voor alt-tekst.
_SIZE_SUFFIX = re.compile(r"[-_]?\d{2,4}x\d{2,4}")
_SCALED = re.compile(r"[-_](scaled|rotated|copy|kopie|final|def|edit|edited|small|large|medium|thumb|thumbnail)\b")
_TRAILING_NUM = re.compile(r"[-_]?\d{1,6}$")
_HEX_BLOB = re.compile(r"\b[0-9a-f]{8,}\b")


def apply_suggestions(result: AuditResult, pages: list[PageData]) -> None:
    """Vul lege `proposed`-waarden in alle fixbare findings van `result`."""
    by_url: dict[str, PageData] = {}
    for p in pages:
        if not p.ok:
            continue
        by_url[normalize_url(p.final_url)] = p
        by_url.setdefault(normalize_url(p.url), p)

    site_name = _derive_site_name(pages, result.base_url)

    for finding in result.findings:
        if finding.fix_type == FixType.MANUAL or not finding.targets:
            continue
        for target in finding.targets:
            if target.proposed.strip():
                continue  # al door AI of eerder gevuld
            page = by_url.get(normalize_url(target.url))
            suggestion, note = _suggest_for(finding.fix_type, target, page, site_name)
            if suggestion:
                target.proposed = suggestion
                if not target.note:
                    target.note = note

    # Alt-targets zonder bruikbare suggestie laten vervallen: die kunnen we niet
    # zinvol automatisch fixen. De finding zelf blijft staan als advies.
    for finding in result.findings:
        if finding.fix_type == FixType.ALT_TEXT:
            finding.targets = [t for t in finding.targets if t.proposed.strip()]


def _suggest_for(
    fix_type: FixType, target, page: Optional[PageData], site_name: str
) -> tuple[str, str]:
    if fix_type == FixType.SEO_TITLE:
        return _suggest_title(target, page, site_name)
    if fix_type == FixType.SEO_DESCRIPTION:
        return _suggest_description(target, page)
    if fix_type == FixType.ALT_TEXT:
        return _suggest_alt(target)
    return "", ""


def _suggest_title(target, page: Optional[PageData], site_name: str) -> tuple[str, str]:
    """Titel <= 60 tekens: kort de bestaande in, of bouw uit H1 + sitenaam."""
    current = _clean(target.current)
    suffix = f" | {site_name}" if site_name else ""

    if current and len(current) > 60:
        base = current.split("|")[0].split("–")[0].split("-")[0].strip() or current
        trimmed = _truncate_words(base, 60 - len(suffix) if suffix else 60)
        proposed = (trimmed + suffix) if suffix and len(trimmed) + len(suffix) <= 60 else trimmed
        return proposed[:60].strip(), "Ingekort tot ≤60 tekens; controleer of de kernwoorden vooraan staan."

    # Missend of te kort: bouw uit H1.
    h1 = _first_h1(page)
    core = h1 or current
    if not core:
        return "", ""
    core = _clean(core)
    if suffix and len(core) + len(suffix) <= 60:
        proposed = core + suffix
    else:
        proposed = _truncate_words(core, 60)
    return proposed.strip(), "Opgesteld uit de H1-kop; pas aan naar een pakkende, unieke titel."


def _suggest_description(target, page: Optional[PageData]) -> tuple[str, str]:
    text = _visible_text(page)
    if not text or len(text) < 40:
        return "", ""
    proposed = _truncate_words(text, 155)
    # Rond af op een zin waar dat netjes kan.
    m = list(re.finditer(r"[.!?]", proposed))
    if m and m[-1].end() >= 70:
        proposed = proposed[: m[-1].end()]
    return proposed.strip(), "Voorstel op basis van de eerste alinea; controleer vóór publicatie."


def _suggest_alt(target) -> tuple[str, str]:
    src = target.media_src or ""
    name = src.rsplit("/", 1)[-1].split("?")[0]
    name = re.sub(r"\.(jpe?g|png|gif|webp|avif|svg|bmp)$", "", name, flags=re.IGNORECASE)
    name = _SIZE_SUFFIX.sub(" ", name)
    name = _SCALED.sub(" ", name)
    name = _HEX_BLOB.sub(" ", name)
    name = name.replace("-", " ").replace("_", " ").replace("+", " ").replace("%20", " ")
    name = _TRAILING_NUM.sub("", name)
    name = _WS.sub(" ", name).strip()
    letters = re.sub(r"[^a-zA-ZÀ-ÿ]", "", name)
    if len(name) < 3 or len(letters) < 3:
        return "", ""  # bestandsnaam levert niets zinnigs op
    proposed = name[0].upper() + name[1:]
    return proposed[:110], "Afgeleid van de bestandsnaam; beschrijf zo nodig wat er echt op de afbeelding staat."


# ---------- helpers ----------

def _clean(text: str) -> str:
    return _WS.sub(" ", (text or "").replace("\n", " ")).strip()


def _truncate_words(text: str, max_len: int) -> str:
    text = _clean(text)
    if len(text) <= max_len:
        return text
    cut = text[:max_len]
    if " " in cut:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,.;:-–—")


def _first_h1(page: Optional[PageData]) -> str:
    if page is None or page.soup is None:
        return ""
    h1 = page.soup.find("h1")
    return _clean(h1.get_text(" ", strip=True)) if h1 else ""


def _visible_text(page: Optional[PageData]) -> str:
    if page is None or not page.html:
        return ""
    # Vers parsen (NIET page.soup): we strippen elementen weg en mogen de gedeelde,
    # gecachete parse-tree die andere code gebruikt niet destructief muteren.
    try:
        soup = BeautifulSoup(page.html, "lxml")
    except Exception:
        return ""
    container = soup.find("main") or soup.find("article") or soup.body or soup
    for tag in container.find_all(["script", "style", "noscript", "template", "nav", "header", "footer", "aside", "form"]):
        tag.extract()
    return _clean(container.get_text(" ", strip=True))


def _derive_site_name(pages: list[PageData], base_url: str) -> str:
    """Sitenaam uit og:site_name of het staartstuk van de homepage-title."""
    home = None
    for p in pages:
        if not p.ok:
            continue
        if normalize_url(p.final_url) == normalize_url(base_url + "/") or normalize_url(p.url) == normalize_url(base_url + "/"):
            home = p
            break
    if home is None:
        home = next((p for p in pages if p.ok), None)
    if home is None or home.soup is None:
        return ""
    og = home.soup.find("meta", attrs={"property": "og:site_name"})
    if og and og.get("content"):
        return _clean(og["content"])[:40]
    title = home.soup.find("title")
    if title:
        text = _clean(title.get_text())
        for sep in ("|", "–", "-", "·", "—", ":"):
            if sep in text:
                tail = text.split(sep)[-1].strip()
                if 2 <= len(tail) <= 40:
                    return tail
    return ""
