"""Exporteert accountdata naar CSV-bestanden + een samenvatting in Markdown.

De rij-naar-dict-functies werken op attribuut-toegang en zijn daarmee ook
testbaar met eenvoudige namespace-objecten, zonder google-ads geïnstalleerd.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

from . import queries
from .models import micros_to_eur


def _enum_name(value: Any) -> str:
    """Naam van een proto-enum ('ENABLED'), of str(value) als fallback."""
    return getattr(value, "name", None) or str(value)


def _texts(assets: Iterable[Any]) -> str:
    """Voegt AdTextAssets samen tot 'tekst | tekst | …'."""
    return " | ".join(str(getattr(a, "text", a)) for a in assets)


def campaign_row(row: Any) -> dict[str, Any]:
    m = row.metrics
    return {
        "campagne_id": row.campaign.id,
        "campagne": row.campaign.name,
        "status": _enum_name(row.campaign.status),
        "type": _enum_name(row.campaign.advertising_channel_type),
        "biedstrategie": _enum_name(row.campaign.bidding_strategy_type),
        "dagbudget_eur": micros_to_eur(row.campaign_budget.amount_micros),
        "vertoningen": m.impressions,
        "klikken": m.clicks,
        "kosten_eur": micros_to_eur(m.cost_micros),
        "conversies": round(m.conversions, 2),
        "conversiewaarde_eur": round(m.conversions_value, 2),
        "vertoningsaandeel": round(m.search_impression_share, 4),
        "verloren_door_budget": round(m.search_budget_lost_impression_share, 4),
    }


def ad_group_row(row: Any) -> dict[str, Any]:
    m = row.metrics
    return {
        "campagne": row.campaign.name,
        "advertentiegroep_id": row.ad_group.id,
        "advertentiegroep": row.ad_group.name,
        "status": _enum_name(row.ad_group.status),
        "vertoningen": m.impressions,
        "klikken": m.clicks,
        "kosten_eur": micros_to_eur(m.cost_micros),
        "conversies": round(m.conversions, 2),
    }


def keyword_row(row: Any) -> dict[str, Any]:
    crit = row.ad_group_criterion
    m = row.metrics
    return {
        "campagne": row.campaign.name,
        "advertentiegroep_id": row.ad_group.id,
        "advertentiegroep": row.ad_group.name,
        "criterion_id": crit.criterion_id,
        "zoekwoord": crit.keyword.text,
        "matchtype": _enum_name(crit.keyword.match_type),
        "status": _enum_name(crit.status),
        "kwaliteitsscore": crit.quality_info.quality_score or "",
        "vertoningen": m.impressions,
        "klikken": m.clicks,
        "kosten_eur": micros_to_eur(m.cost_micros),
        "conversies": round(m.conversions, 2),
    }


def search_term_row(row: Any) -> dict[str, Any]:
    m = row.metrics
    return {
        "campagne": row.campaign.name,
        "advertentiegroep": row.ad_group.name,
        "zoekterm": row.search_term_view.search_term,
        "status": _enum_name(row.search_term_view.status),
        "vertoningen": m.impressions,
        "klikken": m.clicks,
        "kosten_eur": micros_to_eur(m.cost_micros),
        "conversies": round(m.conversions, 2),
    }


def ad_row(row: Any) -> dict[str, Any]:
    ad = row.ad_group_ad.ad
    rsa = ad.responsive_search_ad
    m = row.metrics
    return {
        "campagne": row.campaign.name,
        "advertentiegroep_id": row.ad_group.id,
        "advertentiegroep": row.ad_group.name,
        "advertentie_id": ad.id,
        "type": _enum_name(ad.type_),
        "status": _enum_name(row.ad_group_ad.status),
        "sterkte": _enum_name(row.ad_group_ad.ad_strength),
        "final_url": "; ".join(ad.final_urls),
        "koppen": _texts(rsa.headlines),
        "beschrijvingen": _texts(rsa.descriptions),
        "vertoningen": m.impressions,
        "klikken": m.clicks,
        "conversies": round(m.conversions, 2),
    }


def negative_keyword_row(row: Any) -> dict[str, Any]:
    crit = row.campaign_criterion
    return {
        "campagne_id": row.campaign.id,
        "campagne": row.campaign.name,
        "criterion_id": crit.criterion_id,
        "zoekwoord": crit.keyword.text,
        "matchtype": _enum_name(crit.keyword.match_type),
    }


def conversion_action_row(row: Any) -> dict[str, Any]:
    ca = row.conversion_action
    return {
        "id": ca.id,
        "naam": ca.name,
        "type": _enum_name(ca.type_),
        "categorie": _enum_name(ca.category),
        "status": _enum_name(ca.status),
        "primair": bool(ca.primary_for_goal),
        "telling": _enum_name(ca.counting_type),
    }


def write_csv(path: Path, rows: list[dict[str, Any]]) -> int:
    """Schrijft rijen naar CSV (ook een leeg bestand met melding als er niets is)."""
    if not rows:
        path.write_text("(geen gegevens in deze periode)\n", encoding="utf-8")
        return 0
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


@dataclass
class ExportSpec:
    """Eén export: bestandsnaam, query en rij-converter."""
    filename: str
    query: str
    converter: Callable[[Any], dict[str, Any]]
    dated: bool = True  # of de query een {date_range} placeholder heeft


EXPORTS: list[ExportSpec] = [
    ExportSpec("campagnes.csv", queries.CAMPAIGNS, campaign_row),
    ExportSpec("advertentiegroepen.csv", queries.AD_GROUPS, ad_group_row),
    ExportSpec("zoekwoorden.csv", queries.KEYWORDS, keyword_row),
    ExportSpec("zoektermen.csv", queries.SEARCH_TERMS, search_term_row),
    ExportSpec("advertenties.csv", queries.ADS, ad_row),
    ExportSpec("negatieve-zoekwoorden.csv", queries.NEGATIVE_KEYWORDS,
               negative_keyword_row, dated=False),
    ExportSpec("conversieacties.csv", queries.CONVERSION_ACTIONS,
               conversion_action_row, dated=False),
]


def run_export(client: Any, out_dir: Path, days: int, quiet: bool = False) -> dict[str, int]:
    """Draait alle exports; retourneert {bestandsnaam: aantal rijen}."""
    out_dir.mkdir(parents=True, exist_ok=True)
    date_range = queries.date_range_clause(days)
    counts: dict[str, int] = {}

    for spec in EXPORTS:
        query = spec.query.format(date_range=date_range) if spec.dated else spec.query
        rows = [spec.converter(r) for r in client.search(query)]
        counts[spec.filename] = write_csv(out_dir / spec.filename, rows)
        if not quiet:
            print(f"  {spec.filename}: {counts[spec.filename]} rijen")

    _write_summary(client, out_dir, days, counts)
    return counts


def _write_summary(client: Any, out_dir: Path, days: int, counts: dict[str, int]) -> None:
    """Schrijft samenvatting.md met accountgegevens en export-overzicht."""
    account = client.search_one(queries.ACCOUNT)
    lines = ["# Google Ads-export — samenvatting", ""]
    if account is not None:
        c = account.customer
        lines += [
            f"- **Account**: {c.descriptive_name} ({c.id})",
            f"- **Valuta**: {c.currency_code} — **tijdzone**: {c.time_zone}",
        ]
    lines += [
        f"- **Periode**: afgelopen {days} dagen",
        "",
        "| Bestand | Rijen |",
        "|---|---|",
    ]
    lines += [f"| {name} | {n} |" for name, n in counts.items()]
    lines += [
        "",
        "Analyseer deze export met het team: open Claude Code en gebruik",
        "`/google-ads-team Beoordeel de export in deze map.`",
        "",
    ]
    (out_dir / "samenvatting.md").write_text("\n".join(lines), encoding="utf-8")
