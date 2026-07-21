"""Voert plan-acties uit via de Google Ads API — uitsluitend na goedkeuring.

Werkwijze per actie:
1. huidige situatie ophalen (voor context én de inverse/rollback);
2. tonen wat er gaat gebeuren en om bevestiging vragen;
3. de mutatie uitvoeren;
4. verifiëren door de waarde opnieuw op te halen;
5. de inverse vastleggen in het rollback-log.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable

from .client import AdsClient
from .models import (
    Action,
    Plan,
    RollbackEntry,
    build_inverse,
    describe_action,
    eur_to_micros,
    micros_to_eur,
)


@dataclass
class ApplyResult:
    """Telling van de uitkomst van een apply- of rollback-run."""
    done: int = 0
    skipped: int = 0
    failed: int = 0
    entries: list[RollbackEntry] = field(default_factory=list)


# ======================================================================
# Huidige situatie ophalen (context + inverse)
# ======================================================================

def _fetch_previous(client: AdsClient, action: Action) -> dict[str, Any]:
    """Haalt de oude waarden op die nodig zijn voor context en rollback."""
    p = action.params
    if action.type == "pause_keyword":
        row = client.search_one(
            "SELECT ad_group_criterion.status, ad_group_criterion.keyword.text "
            "FROM ad_group_criterion "
            f"WHERE ad_group.id = {int(p['ad_group_id'])} "
            f"AND ad_group_criterion.criterion_id = {int(p['criterion_id'])}"
        )
        if row is None:
            raise LookupError("zoekwoord niet gevonden in het account")
        crit = row.ad_group_criterion
        return {
            "status": getattr(crit.status, "name", str(crit.status)),
            "text": crit.keyword.text,
        }
    if action.type in ("pause_campaign", "enable_campaign", "set_campaign_budget"):
        row = client.search_one(
            "SELECT campaign.name, campaign.status, campaign_budget.resource_name, "
            "campaign_budget.amount_micros FROM campaign "
            f"WHERE campaign.id = {int(p['campaign_id'])}"
        )
        if row is None:
            raise LookupError("campagne niet gevonden in het account")
        return {
            "name": row.campaign.name,
            "status": getattr(row.campaign.status, "name", str(row.campaign.status)),
            "budget_resource_name": row.campaign_budget.resource_name,
            "amount_micros": int(row.campaign_budget.amount_micros),
        }
    return {}


def _describe_current(action: Action, previous: dict[str, Any]) -> str:
    """Leesbare regel over de huidige situatie, voor het bevestigingsscherm."""
    if action.type == "pause_keyword":
        return f"nu: {previous.get('text')!r}, status {previous.get('status')}"
    if action.type in ("pause_campaign", "enable_campaign"):
        return f"nu: {previous.get('name')!r}, status {previous.get('status')}"
    if action.type == "set_campaign_budget":
        return (
            f"nu: {previous.get('name')!r}, dagbudget "
            f"€{micros_to_eur(int(previous.get('amount_micros', 0))):.2f}"
        )
    return ""


# ======================================================================
# Mutaties
# ======================================================================

def _update_mask(client: AdsClient, operation: Any, updated: Any) -> None:
    """Zet het update_mask op basis van de gewijzigde velden."""
    from google.api_core import protobuf_helpers

    client.client.copy_from(
        operation.update_mask, protobuf_helpers.field_mask(None, updated._pb)
    )


def _execute(client: AdsClient, action: Action, previous: dict[str, Any]) -> str:
    """Voert één actie uit; retourneert de resource_name van het resultaat."""
    p = action.params
    cid = client.customer_id

    if action.type == "add_negative_keyword":
        svc = client.service("CampaignCriterionService")
        op = client.get_type("CampaignCriterionOperation")
        crit = op.create
        crit.campaign = client.service("CampaignService").campaign_path(
            cid, int(p["campaign_id"])
        )
        crit.negative = True
        crit.keyword.text = str(p["text"])
        crit.keyword.match_type = client.enum(
            "KeywordMatchTypeEnum", str(p.get("match_type", "BROAD")).upper()
        )
        resp = svc.mutate_campaign_criteria(customer_id=cid, operations=[op])
        return resp.results[0].resource_name

    if action.type == "pause_keyword":
        svc = client.service("AdGroupCriterionService")
        op = client.get_type("AdGroupCriterionOperation")
        crit = op.update
        crit.resource_name = svc.ad_group_criterion_path(
            cid, int(p["ad_group_id"]), int(p["criterion_id"])
        )
        crit.status = client.enum("AdGroupCriterionStatusEnum", "PAUSED")
        _update_mask(client, op, crit)
        resp = svc.mutate_ad_group_criteria(customer_id=cid, operations=[op])
        return resp.results[0].resource_name

    if action.type in ("pause_campaign", "enable_campaign"):
        target = "PAUSED" if action.type == "pause_campaign" else "ENABLED"
        svc = client.service("CampaignService")
        op = client.get_type("CampaignOperation")
        camp = op.update
        camp.resource_name = svc.campaign_path(cid, int(p["campaign_id"]))
        camp.status = client.enum("CampaignStatusEnum", target)
        _update_mask(client, op, camp)
        resp = svc.mutate_campaigns(customer_id=cid, operations=[op])
        return resp.results[0].resource_name

    if action.type == "set_campaign_budget":
        svc = client.service("CampaignBudgetService")
        op = client.get_type("CampaignBudgetOperation")
        budget = op.update
        budget.resource_name = previous["budget_resource_name"]
        budget.amount_micros = eur_to_micros(float(p["amount_eur"]))
        _update_mask(client, op, budget)
        resp = svc.mutate_campaign_budgets(customer_id=cid, operations=[op])
        return resp.results[0].resource_name

    if action.type == "add_responsive_search_ad":
        svc = client.service("AdGroupAdService")
        op = client.get_type("AdGroupAdOperation")
        aga = op.create
        aga.ad_group = client.service("AdGroupService").ad_group_path(
            cid, int(p["ad_group_id"])
        )
        aga.status = client.enum(
            "AdGroupAdStatusEnum", str(p.get("status", "PAUSED")).upper()
        )
        ad = aga.ad
        ad.final_urls.append(str(p["final_url"]))
        rsa = ad.responsive_search_ad
        for text in p["headlines"]:
            asset = client.get_type("AdTextAsset")
            asset.text = str(text)
            rsa.headlines.append(asset)
        for text in p["descriptions"]:
            asset = client.get_type("AdTextAsset")
            asset.text = str(text)
            rsa.descriptions.append(asset)
        if p.get("path1"):
            rsa.path1 = str(p["path1"])
        if p.get("path2"):
            rsa.path2 = str(p["path2"])
        resp = svc.mutate_ad_group_ads(customer_id=cid, operations=[op])
        return resp.results[0].resource_name

    raise ValueError(f"Onbekend actietype: {action.type!r}")


def _verify(client: AdsClient, action: Action, resource_name: str) -> bool:
    """Leest de gewijzigde waarde terug om te controleren dat het echt is opgeslagen."""
    p = action.params
    if action.type == "add_negative_keyword":
        row = client.search_one(
            "SELECT campaign_criterion.resource_name FROM campaign_criterion "
            f"WHERE campaign_criterion.resource_name = '{resource_name}'"
        )
        return row is not None
    if action.type == "pause_keyword":
        row = client.search_one(
            "SELECT ad_group_criterion.status FROM ad_group_criterion "
            f"WHERE ad_group_criterion.resource_name = '{resource_name}'"
        )
        return row is not None and getattr(
            row.ad_group_criterion.status, "name", ""
        ) == "PAUSED"
    if action.type in ("pause_campaign", "enable_campaign"):
        expected = "PAUSED" if action.type == "pause_campaign" else "ENABLED"
        row = client.search_one(
            "SELECT campaign.status FROM campaign "
            f"WHERE campaign.resource_name = '{resource_name}'"
        )
        return row is not None and getattr(row.campaign.status, "name", "") == expected
    if action.type == "set_campaign_budget":
        row = client.search_one(
            "SELECT campaign_budget.amount_micros FROM campaign_budget "
            f"WHERE campaign_budget.resource_name = '{resource_name}'"
        )
        return row is not None and int(row.campaign_budget.amount_micros) == eur_to_micros(
            float(p["amount_eur"])
        )
    if action.type == "add_responsive_search_ad":
        row = client.search_one(
            "SELECT ad_group_ad.ad.id FROM ad_group_ad "
            f"WHERE ad_group_ad.resource_name = '{resource_name}'"
        )
        return row is not None
    return False


# ======================================================================
# Apply
# ======================================================================

def apply_plan(
    client: AdsClient,
    plan: Plan,
    dry_run: bool = False,
    yes_all: bool = False,
    ask: Callable[[str], str] = input,
    out: Callable[[str], None] = print,
) -> ApplyResult:
    """Loopt de acties langs; vraagt per actie bevestiging (tenzij yes_all/dry_run)."""
    result = ApplyResult()
    stop = False

    for i, action in enumerate(plan.actions):
        out(f"\n[{i + 1}/{len(plan.actions)}] {describe_action(action)}")
        if action.reason:
            out(f"    reden: {action.reason}")

        try:
            previous = _fetch_previous(client, action)
        except LookupError as exc:
            out(f"    ⚠ overgeslagen: {exc}")
            result.skipped += 1
            continue
        current = _describe_current(action, previous)
        if current:
            out(f"    {current}")

        if dry_run:
            out("    (dry-run: niets uitgevoerd)")
            result.skipped += 1
            continue

        if stop:
            result.skipped += 1
            continue

        if not yes_all:
            answer = ask("    Uitvoeren? [j]a / [n]ee / [a]lles / [s]top: ").strip().lower()
            if answer in ("a", "alles"):
                yes_all = True
            elif answer in ("s", "stop", "q", "quit"):
                stop = True
                result.skipped += 1
                out("    gestopt; resterende acties worden overgeslagen.")
                continue
            elif answer not in ("j", "ja", "y", "yes"):
                result.skipped += 1
                out("    overgeslagen.")
                continue

        try:
            resource_name = _execute(client, action, previous)
        except Exception as exc:
            out(f"    ✗ mislukt: {exc}")
            result.failed += 1
            continue

        verified = False
        try:
            verified = _verify(client, action, resource_name)
        except Exception as exc:
            out(f"    ⚠ verificatie mislukte: {exc}")
        out("    ✓ uitgevoerd en geverifieerd" if verified
            else "    ⚠ uitgevoerd, maar verificatie kon de wijziging niet bevestigen")

        result.done += 1
        result.entries.append(
            RollbackEntry(
                action=action.to_dict(),
                inverse=build_inverse(action, resource_name, previous),
                resource_name=resource_name,
            )
        )

    return result


def rollback_log_json(customer_id: str, entries: list[RollbackEntry], created: str) -> str:
    return json.dumps(
        {
            "version": 1,
            "customer_id": customer_id,
            "created": created,
            "executed": [e.to_dict() for e in entries],
        },
        ensure_ascii=False,
        indent=2,
    )


# ======================================================================
# Rollback
# ======================================================================

def _execute_inverse(client: AdsClient, inverse: dict[str, Any]) -> None:
    """Voert één inverse-operatie uit een rollback-log uit."""
    typ = inverse.get("type")
    resource_name = str(inverse.get("resource_name", ""))

    if typ == "remove_campaign_criterion":
        svc = client.service("CampaignCriterionService")
        op = client.get_type("CampaignCriterionOperation")
        op.remove = resource_name
        svc.mutate_campaign_criteria(customer_id=client.customer_id, operations=[op])
    elif typ == "set_keyword_status":
        svc = client.service("AdGroupCriterionService")
        op = client.get_type("AdGroupCriterionOperation")
        crit = op.update
        crit.resource_name = resource_name
        crit.status = client.enum(
            "AdGroupCriterionStatusEnum", str(inverse.get("status", "ENABLED"))
        )
        _update_mask(client, op, crit)
        svc.mutate_ad_group_criteria(customer_id=client.customer_id, operations=[op])
    elif typ == "set_campaign_status":
        svc = client.service("CampaignService")
        op = client.get_type("CampaignOperation")
        camp = op.update
        camp.resource_name = resource_name
        camp.status = client.enum(
            "CampaignStatusEnum", str(inverse.get("status", "ENABLED"))
        )
        _update_mask(client, op, camp)
        svc.mutate_campaigns(customer_id=client.customer_id, operations=[op])
    elif typ == "set_budget_micros":
        svc = client.service("CampaignBudgetService")
        op = client.get_type("CampaignBudgetOperation")
        budget = op.update
        budget.resource_name = resource_name
        budget.amount_micros = int(inverse.get("amount_micros", 0))
        _update_mask(client, op, budget)
        svc.mutate_campaign_budgets(customer_id=client.customer_id, operations=[op])
    elif typ == "remove_ad":
        svc = client.service("AdGroupAdService")
        op = client.get_type("AdGroupAdOperation")
        op.remove = resource_name
        svc.mutate_ad_group_ads(customer_id=client.customer_id, operations=[op])
    else:
        raise ValueError(f"Onbekend inverse-type: {typ!r}")


def rollback(
    client: AdsClient,
    log_data: dict[str, Any],
    yes_all: bool = False,
    ask: Callable[[str], str] = input,
    out: Callable[[str], None] = print,
) -> ApplyResult:
    """Draait de acties uit een rollback-log terug (in omgekeerde volgorde)."""
    result = ApplyResult()
    executed = list(log_data.get("executed", []))

    for i, entry in enumerate(reversed(executed)):
        inverse = entry.get("inverse", {})
        original = entry.get("action", {})
        out(f"\n[{i + 1}/{len(executed)}] Terugdraaien van: "
            f"{describe_action(Action.from_dict(dict(original)))}")
        out(f"    inverse: {inverse.get('type')}")

        if not yes_all:
            answer = ask("    Terugdraaien? [j]a / [n]ee / [a]lles / [s]top: ").strip().lower()
            if answer in ("a", "alles"):
                yes_all = True
            elif answer in ("s", "stop", "q", "quit"):
                result.skipped += len(executed) - i
                out("    gestopt.")
                break
            elif answer not in ("j", "ja", "y", "yes"):
                result.skipped += 1
                out("    overgeslagen.")
                continue

        try:
            _execute_inverse(client, inverse)
            result.done += 1
            out("    ✓ teruggedraaid")
        except Exception as exc:
            result.failed += 1
            out(f"    ✗ mislukt: {exc}")

    return result
