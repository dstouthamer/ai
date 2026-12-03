"""Optionele, betere tekstvoorstellen via de Claude API.

Alleen actief met `--ai-suggest` én een geldige ANTHROPIC_API_KEY. Faalt altijd
stil terug op de heuristiek uit `suggest.py`: als het pakket of de sleutel
ontbreekt, of de API een fout geeft, blijven de heuristische voorstellen staan.

De aanroep is bewust in batches en met een strak schema, zodat het voorspelbaar
en goedkoop blijft.
"""
from __future__ import annotations

import json
import os
from typing import Optional

from .models import AuditResult, FixType, PageData
from .urlutils import normalize_url

# We gebruiken het nieuwste, snelle model voor korte tekstgeneratie.
_MODEL = "claude-sonnet-5"
_MAX_ITEMS_PER_CALL = 20


def enhance_with_ai(
    result: AuditResult,
    pages: list[PageData],
    log=lambda _m: None,
) -> bool:
    """Herschrijf title/description-voorstellen met Claude. Geeft True als er
    daadwerkelijk AI is gebruikt, anders False (dan geldt de heuristiek)."""
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        log("Geen ANTHROPIC_API_KEY gevonden; ik gebruik de ingebouwde tekstvoorstellen.")
        return False
    try:
        import anthropic  # type: ignore
    except ImportError:
        log("Python-pakket 'anthropic' niet geïnstalleerd (pip install anthropic); ik gebruik de heuristiek.")
        return False

    by_url: dict[str, PageData] = {}
    for p in pages:
        if p.ok:
            by_url[normalize_url(p.final_url)] = p
            by_url.setdefault(normalize_url(p.url), p)

    items = _collect_items(result, by_url)
    if not items:
        return False

    try:
        client = anthropic.Anthropic(api_key=api_key)
    except Exception as e:  # noqa: BLE001
        log(f"Kon de Claude-client niet starten ({e}); ik gebruik de heuristiek.")
        return False

    used = False
    for batch in _chunks(items, _MAX_ITEMS_PER_CALL):
        try:
            answers = _ask(client, result, batch, log)
        except Exception as e:  # noqa: BLE001
            log(f"AI-aanroep mislukt ({e}); ik val terug op de heuristiek voor de rest.")
            break
        for item, answer in zip(batch, answers):
            text = (answer or "").strip()
            if text:
                item["target"].proposed = text
                item["target"].note = "Voorstel gegenereerd met Claude; controleer vóór publicatie."
                used = True
    return used


def _collect_items(result: AuditResult, by_url: dict[str, PageData]) -> list[dict]:
    items: list[dict] = []
    for finding in result.findings:
        if finding.fix_type not in (FixType.SEO_TITLE, FixType.SEO_DESCRIPTION):
            continue
        for target in finding.targets:
            page = by_url.get(normalize_url(target.url))
            items.append(
                {
                    "target": target,
                    "kind": "title" if finding.fix_type == FixType.SEO_TITLE else "description",
                    "url": target.url,
                    "current": target.current,
                    "context": _page_context(page),
                }
            )
    return items


def _page_context(page: Optional[PageData]) -> dict:
    if page is None or page.soup is None:
        return {}
    soup = page.soup
    h1 = soup.find("h1")
    for tag in soup.find_all(["script", "style", "noscript", "nav", "header", "footer", "aside", "form"]):
        tag.extract()
    container = soup.find("main") or soup.find("article") or soup.body or soup
    text = " ".join(container.get_text(" ", strip=True).split())[:600]
    return {"h1": h1.get_text(" ", strip=True) if h1 else "", "excerpt": text}


def _ask(client, result: AuditResult, batch: list[dict], log) -> list[str]:
    tasks = []
    for i, item in enumerate(batch):
        tasks.append(
            {
                "id": i,
                "type": item["kind"],
                "url": item["url"],
                "huidige_waarde": item["current"],
                "h1": item["context"].get("h1", ""),
                "fragment": item["context"].get("excerpt", ""),
            }
        )
    system = (
        "Je bent een Nederlandstalige SEO-copywriter. Schrijf voor elke taak een SEO-"
        f"{{title of description}}. Sitetype: {result.site_type.site_type.value}. "
        "Regels: titles 50-60 tekens, uniek, belangrijkste zoekwoord vooraan, geen clickbait. "
        "Descriptions 140-155 tekens, actief, met een reden om te klikken, geen aanhalingstekens. "
        "Schrijf natuurlijk Nederlands. Antwoord UITSLUITEND met een JSON-array van objecten "
        '{"id": <int>, "text": "<voorstel>"}, in dezelfde volgorde, zonder extra uitleg.'
    )
    message = "Taken:\n" + json.dumps(tasks, ensure_ascii=False, indent=2)
    resp = client.messages.create(
        model=_MODEL,
        max_tokens=2000,
        system=system,
        messages=[{"role": "user", "content": message}],
    )
    text = "".join(block.text for block in resp.content if getattr(block, "type", "") == "text")
    data = _parse_json_array(text)
    by_id = {int(o["id"]): str(o.get("text", "")) for o in data if isinstance(o, dict) and "id" in o}
    return [by_id.get(i, "") for i in range(len(batch))]


def _parse_json_array(text: str) -> list:
    text = text.strip()
    start, end = text.find("["), text.rfind("]")
    if start != -1 and end != -1 and end > start:
        text = text[start : end + 1]
    try:
        data = json.loads(text)
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def _chunks(seq: list, n: int):
    for i in range(0, len(seq), n):
        yield seq[i : i + n]
