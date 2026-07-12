"""Gedeelde helpers voor de check-modules: HTML-extractie en tekstbewerking.

Houdt de losse check-modules kort en consistent. Alle functies zijn fail-safe:
ze geven een lege/veilige waarde terug in plaats van te crashen.
"""
from __future__ import annotations

import re
from typing import Optional

from bs4 import BeautifulSoup

from ..models import PageData

_WS = re.compile(r"\s+")
# Elementen die geen 'zichtbare hoofdinhoud' zijn.
_NOISE_TAGS = ["script", "style", "noscript", "template", "nav", "header", "footer", "aside"]


def clean(text: Optional[str]) -> str:
    """Normaliseer whitespace en trim."""
    return _WS.sub(" ", (text or "").replace("\xa0", " ")).strip()


def get_title(page: PageData) -> Optional[str]:
    """De <title>-tekst, of None als er geen <title> is."""
    soup = page.soup
    if soup is None:
        return None
    tag = soup.find("title")
    if tag is None:
        return None
    return clean(tag.get_text())


def get_meta_description(page: PageData) -> Optional[str]:
    """De meta-description, of None als het meta-tag ontbreekt.

    Onderscheid tussen 'ontbreekt' (None) en 'aanwezig maar leeg' ("") is bewust:
    checks reageren daar verschillend op.
    """
    soup = page.soup
    if soup is None:
        return None
    tag = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    if tag is None:
        return None
    return clean(tag.get("content") or "")


def get_meta_robots(page: PageData) -> str:
    """De inhoud van <meta name="robots"> (lowercase), of "" als afwezig."""
    soup = page.soup
    if soup is None:
        return ""
    tag = soup.find("meta", attrs={"name": re.compile(r"^robots$", re.I)})
    if tag is None:
        return ""
    return clean(tag.get("content") or "").lower()


def get_h1s(page: PageData) -> list[str]:
    soup = page.soup
    if soup is None:
        return []
    return [clean(h.get_text(" ", strip=True)) for h in soup.find_all("h1")]


def get_canonicals(page: PageData) -> list[str]:
    soup = page.soup
    if soup is None:
        return []
    out: list[str] = []
    for link in soup.find_all("link"):
        rel = link.get("rel")
        rel_str = " ".join(rel) if isinstance(rel, list) else str(rel or "")
        if rel_str.lower().strip() == "canonical":
            href = clean(link.get("href") or "")
            if href:
                out.append(href)
    return out


def visible_text(page: PageData) -> str:
    """Zichtbare hoofdtekst: neem <main>/<article> indien aanwezig, verwijder ruis."""
    soup = page.soup
    if soup is None:
        return ""
    try:
        work = BeautifulSoup(page.html, "lxml")
    except Exception:
        return ""
    container = work.find("main") or work.find("article") or work.body or work
    for tag in container.find_all(_NOISE_TAGS):
        tag.decompose()
    return clean(container.get_text(" ", strip=True))


def word_count(text: str) -> int:
    return len(text.split()) if text else 0


def examples(urls: list[str], n: int = 3) -> str:
    """Korte NL-opsomming van voorbeeld-URL's voor in een beschrijving."""
    from ..urlutils import display_url

    shown = [display_url(u, 70) for u in urls[:n]]
    joined = ", ".join(shown)
    if len(urls) > n:
        joined += f" en nog {len(urls) - n} andere"
    return joined


def pages_label(n: int) -> str:
    return "1 pagina" if n == 1 else f"{n} pagina's"
