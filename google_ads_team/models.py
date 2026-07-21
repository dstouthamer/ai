"""Datatypen voor plannen, acties en rollback-logs.

Een *plan* is een JSON-bestand met acties die het team voorstelt; `apply`
voert ze pas uit na goedkeuring. Elke uitgevoerde actie levert een
*rollback-entry* op waarmee `rollback` de wijziging terugdraait.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

# Ondersteunde actietypen in een plan.
ACTION_TYPES = (
    "add_negative_keyword",
    "pause_keyword",
    "pause_campaign",
    "enable_campaign",
    "set_campaign_budget",
    "add_responsive_search_ad",
)

MATCH_TYPES = ("EXACT", "PHRASE", "BROAD")

# Limieten van responsieve zoekadvertenties (RSA).
RSA_MIN_HEADLINES = 3
RSA_MAX_HEADLINES = 15
RSA_MAX_HEADLINE_LEN = 30
RSA_MIN_DESCRIPTIONS = 2
RSA_MAX_DESCRIPTIONS = 4
RSA_MAX_DESCRIPTION_LEN = 90


def eur_to_micros(amount: float) -> int:
    """Zet euro's om naar micros (de eenheid van de Google Ads API)."""
    return int(round(amount * 1_000_000))


def micros_to_eur(micros: int) -> float:
    """Zet micros om naar euro's, afgerond op centen."""
    return round(micros / 1_000_000, 2)


def normalize_customer_id(raw: str) -> str:
    """Normaliseert een klant-ID: '123-456-7890' → '1234567890'."""
    digits = "".join(ch for ch in str(raw) if ch.isdigit())
    return digits


@dataclass
class Action:
    """Eén voorgestelde wijziging in een plan."""
    type: str
    params: dict[str, Any] = field(default_factory=dict)
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"type": self.type, **self.params}
        if self.reason:
            d["reason"] = self.reason
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Action":
        d = dict(d)
        typ = str(d.pop("type", ""))
        reason = str(d.pop("reason", ""))
        return cls(type=typ, params=d, reason=reason)


@dataclass
class Plan:
    """Een plan-bestand: acties voor één Google Ads-account."""
    customer_id: str
    actions: list[Action] = field(default_factory=list)
    created: str = ""
    notes: str = ""
    version: int = 1

    def to_json(self) -> str:
        return json.dumps(
            {
                "version": self.version,
                "customer_id": self.customer_id,
                "created": self.created,
                "notes": self.notes,
                "actions": [a.to_dict() for a in self.actions],
            },
            ensure_ascii=False,
            indent=2,
        )

    @classmethod
    def from_json(cls, text: str) -> "Plan":
        data = json.loads(text)
        return cls(
            customer_id=normalize_customer_id(data.get("customer_id", "")),
            actions=[Action.from_dict(a) for a in data.get("actions", [])],
            created=str(data.get("created", "")),
            notes=str(data.get("notes", "")),
            version=int(data.get("version", 1)),
        )


def _require(params: dict[str, Any], keys: list[str], errors: list[str], ctx: str) -> bool:
    ok = True
    for key in keys:
        if key not in params or params[key] in (None, ""):
            errors.append(f"{ctx}: veld '{key}' ontbreekt")
            ok = False
    return ok


def validate_action(action: Action, index: int) -> list[str]:
    """Valideert één actie; retourneert een lijst foutmeldingen (leeg = geldig)."""
    errors: list[str] = []
    ctx = f"actie {index + 1} ({action.type or 'zonder type'})"
    p = action.params

    if action.type not in ACTION_TYPES:
        errors.append(f"{ctx}: onbekend actietype; toegestaan: {', '.join(ACTION_TYPES)}")
        return errors

    if action.type == "add_negative_keyword":
        if _require(p, ["campaign_id", "text"], errors, ctx):
            match = str(p.get("match_type", "BROAD")).upper()
            if match not in MATCH_TYPES:
                errors.append(f"{ctx}: match_type '{match}' is ongeldig ({'/'.join(MATCH_TYPES)})")
    elif action.type == "pause_keyword":
        _require(p, ["ad_group_id", "criterion_id"], errors, ctx)
    elif action.type in ("pause_campaign", "enable_campaign"):
        _require(p, ["campaign_id"], errors, ctx)
    elif action.type == "set_campaign_budget":
        if _require(p, ["campaign_id", "amount_eur"], errors, ctx):
            try:
                amount = float(p["amount_eur"])
                if amount <= 0:
                    errors.append(f"{ctx}: amount_eur moet groter dan 0 zijn")
                elif amount > 10_000:
                    errors.append(f"{ctx}: amount_eur {amount} lijkt onwaarschijnlijk hoog (>€10.000/dag)")
            except (TypeError, ValueError):
                errors.append(f"{ctx}: amount_eur is geen getal")
    elif action.type == "add_responsive_search_ad":
        if _require(p, ["ad_group_id", "final_url", "headlines", "descriptions"], errors, ctx):
            url = str(p["final_url"])
            if not url.startswith(("http://", "https://")):
                errors.append(f"{ctx}: final_url moet met http(s):// beginnen")
            headlines = p.get("headlines") or []
            descriptions = p.get("descriptions") or []
            if not (RSA_MIN_HEADLINES <= len(headlines) <= RSA_MAX_HEADLINES):
                errors.append(
                    f"{ctx}: {len(headlines)} koppen; vereist {RSA_MIN_HEADLINES}–{RSA_MAX_HEADLINES}"
                )
            if not (RSA_MIN_DESCRIPTIONS <= len(descriptions) <= RSA_MAX_DESCRIPTIONS):
                errors.append(
                    f"{ctx}: {len(descriptions)} beschrijvingen; vereist "
                    f"{RSA_MIN_DESCRIPTIONS}–{RSA_MAX_DESCRIPTIONS}"
                )
            for i, h in enumerate(headlines, 1):
                if len(str(h)) > RSA_MAX_HEADLINE_LEN:
                    errors.append(
                        f"{ctx}: kop {i} is {len(str(h))} tekens (max {RSA_MAX_HEADLINE_LEN}): {h!r}"
                    )
            for i, d in enumerate(descriptions, 1):
                if len(str(d)) > RSA_MAX_DESCRIPTION_LEN:
                    errors.append(
                        f"{ctx}: beschrijving {i} is {len(str(d))} tekens "
                        f"(max {RSA_MAX_DESCRIPTION_LEN}): {d!r}"
                    )
            status = str(p.get("status", "PAUSED")).upper()
            if status not in ("PAUSED", "ENABLED"):
                errors.append(f"{ctx}: status moet PAUSED of ENABLED zijn")

    return errors


def validate_plan(plan: Plan) -> list[str]:
    """Valideert een volledig plan; retourneert alle foutmeldingen."""
    errors: list[str] = []
    if not plan.customer_id:
        errors.append("plan: customer_id ontbreekt")
    if not plan.actions:
        errors.append("plan: geen acties gevonden")
    for i, action in enumerate(plan.actions):
        errors.extend(validate_action(action, i))
    return errors


def describe_action(action: Action) -> str:
    """Korte, leesbare omschrijving van een actie voor het bevestigingsscherm."""
    p = action.params
    if action.type == "add_negative_keyword":
        return (
            f"Negatief zoekwoord toevoegen aan campagne {p.get('campaign_id')}: "
            f"{p.get('text')!r} ({str(p.get('match_type', 'BROAD')).upper()})"
        )
    if action.type == "pause_keyword":
        label = p.get("text") or f"criterion {p.get('criterion_id')}"
        return f"Zoekwoord pauzeren in advertentiegroep {p.get('ad_group_id')}: {label}"
    if action.type == "pause_campaign":
        return f"Campagne {p.get('campaign_id')} pauzeren"
    if action.type == "enable_campaign":
        return f"Campagne {p.get('campaign_id')} inschakelen"
    if action.type == "set_campaign_budget":
        return (
            f"Dagbudget van campagne {p.get('campaign_id')} "
            f"instellen op €{float(p.get('amount_eur', 0)):.2f}"
        )
    if action.type == "add_responsive_search_ad":
        n_h = len(p.get("headlines") or [])
        n_d = len(p.get("descriptions") or [])
        status = str(p.get("status", "PAUSED")).upper()
        return (
            f"Nieuwe RSA ({n_h} koppen, {n_d} beschrijvingen, status {status}) "
            f"in advertentiegroep {p.get('ad_group_id')} → {p.get('final_url')}"
        )
    return f"Onbekende actie: {action.type}"


@dataclass
class RollbackEntry:
    """Inverse van één uitgevoerde actie, genoeg om die terug te draaien."""
    action: dict[str, Any]
    inverse: dict[str, Any]
    resource_name: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "inverse": self.inverse,
            "resource_name": self.resource_name,
        }


def build_inverse(action: Action, resource_name: str, previous: dict[str, Any]) -> dict[str, Any]:
    """Bepaalt de inverse-operatie voor een uitgevoerde actie.

    `previous` bevat de oude waarden die vóór de mutatie zijn opgehaald
    (bijv. de vorige status of het vorige budget in micros).
    """
    if action.type == "add_negative_keyword":
        return {"type": "remove_campaign_criterion", "resource_name": resource_name}
    if action.type == "pause_keyword":
        return {
            "type": "set_keyword_status",
            "resource_name": resource_name,
            "status": previous.get("status", "ENABLED"),
        }
    if action.type in ("pause_campaign", "enable_campaign"):
        return {
            "type": "set_campaign_status",
            "resource_name": resource_name,
            "status": previous.get("status", "ENABLED"),
        }
    if action.type == "set_campaign_budget":
        return {
            "type": "set_budget_micros",
            "resource_name": resource_name,
            "amount_micros": int(previous.get("amount_micros", 0)),
        }
    if action.type == "add_responsive_search_ad":
        return {"type": "remove_ad", "resource_name": resource_name}
    raise ValueError(f"Geen inverse bekend voor actietype {action.type!r}")
