"""Tests voor google_ads_team — alles zonder google-ads-installatie of netwerk."""
from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from google_ads_team import queries
from google_ads_team.exporter import (
    ad_row,
    campaign_row,
    keyword_row,
    negative_keyword_row,
    search_term_row,
    write_csv,
)
from google_ads_team.models import (
    Action,
    Plan,
    build_inverse,
    describe_action,
    eur_to_micros,
    micros_to_eur,
    normalize_customer_id,
    validate_plan,
)


# ======================================================================
# models
# ======================================================================

def test_micros_roundtrip():
    assert eur_to_micros(12.5) == 12_500_000
    assert micros_to_eur(12_500_000) == 12.5
    assert micros_to_eur(eur_to_micros(0.01)) == 0.01


def test_normalize_customer_id():
    assert normalize_customer_id("123-456-7890") == "1234567890"
    assert normalize_customer_id(" 123 456 7890 ") == "1234567890"


def _valid_plan() -> Plan:
    return Plan(
        customer_id="1234567890",
        actions=[
            Action("add_negative_keyword",
                   {"campaign_id": 1, "text": "gratis", "match_type": "PHRASE"}),
            Action("pause_keyword", {"ad_group_id": 2, "criterion_id": 3}),
            Action("set_campaign_budget", {"campaign_id": 1, "amount_eur": 25.0}),
            Action("add_responsive_search_ad", {
                "ad_group_id": 2,
                "final_url": "https://example.nl/warmtepomp",
                "headlines": ["Warmtepomp nodig?", "Binnen 48 uur offerte", "Erkend installateur"],
                "descriptions": ["Vraag vrijblijvend een offerte aan.",
                                 "Vakkundig geïnstalleerd, inclusief subsidieadvies."],
            }),
        ],
    )


def test_valid_plan_passes():
    assert validate_plan(_valid_plan()) == []


def test_plan_json_roundtrip():
    plan = _valid_plan()
    parsed = Plan.from_json(plan.to_json())
    assert parsed.customer_id == plan.customer_id
    assert [a.type for a in parsed.actions] == [a.type for a in plan.actions]
    assert parsed.actions[0].params["text"] == "gratis"


def test_invalid_plan_reports_errors():
    plan = Plan(
        customer_id="",
        actions=[
            Action("verwijder_alles", {}),
            Action("add_negative_keyword", {"campaign_id": 1, "text": "x",
                                            "match_type": "FUZZY"}),
            Action("set_campaign_budget", {"campaign_id": 1, "amount_eur": -5}),
            Action("add_responsive_search_ad", {
                "ad_group_id": 2,
                "final_url": "example.nl",
                "headlines": ["Deze kop is veel en veel en veel te lang voor een RSA"],
                "descriptions": ["te weinig"],
            }),
        ],
    )
    errors = validate_plan(plan)
    text = "\n".join(errors)
    assert "customer_id ontbreekt" in text
    assert "onbekend actietype" in text
    assert "FUZZY" in text
    assert "groter dan 0" in text
    assert "http(s)" in text
    assert "koppen" in text            # te weinig koppen
    assert "tekens" in text            # kop te lang
    assert "beschrijvingen" in text    # te weinig beschrijvingen


def test_describe_action_is_dutch_and_concrete():
    desc = describe_action(Action("set_campaign_budget",
                                  {"campaign_id": 7, "amount_eur": 12.5}))
    assert "€12.50" in desc and "7" in desc


def test_build_inverse_for_each_type():
    inv = build_inverse(Action("add_negative_keyword", {}), "customers/1/campaignCriteria/2~3", {})
    assert inv["type"] == "remove_campaign_criterion"

    inv = build_inverse(Action("pause_keyword", {}), "rn", {"status": "ENABLED"})
    assert inv == {"type": "set_keyword_status", "resource_name": "rn", "status": "ENABLED"}

    inv = build_inverse(Action("pause_campaign", {}), "rn", {"status": "ENABLED"})
    assert inv["type"] == "set_campaign_status" and inv["status"] == "ENABLED"

    inv = build_inverse(Action("set_campaign_budget", {}), "rn", {"amount_micros": 5_000_000})
    assert inv == {"type": "set_budget_micros", "resource_name": "rn",
                   "amount_micros": 5_000_000}

    inv = build_inverse(Action("add_responsive_search_ad", {}), "rn", {})
    assert inv["type"] == "remove_ad"

    with pytest.raises(ValueError):
        build_inverse(Action("onzin", {}), "rn", {})


# ======================================================================
# config
# ======================================================================

def test_extract_auth_code():
    from google_ads_team.config import extract_auth_code

    url = "http://localhost/?state=xyz&code=4/0AbCd-EfGh&scope=https%3A%2F%2Fwww.googleapis.com%2Fauth%2Fadwords"
    assert extract_auth_code(url) == "4/0AbCd-EfGh"
    assert extract_auth_code("  4/0AbCd-EfGh \n") == "4/0AbCd-EfGh"
    assert extract_auth_code('"4/0AbCd"') == "4/0AbCd"


def test_update_yaml_values(tmp_path: Path):
    from google_ads_team.config import update_yaml_values, write_template

    path = tmp_path / "google-ads.yaml"
    assert not update_yaml_values(path, {"client_id": "x"})  # bestand ontbreekt

    write_template(path)
    assert update_yaml_values(path, {
        "client_id": "id.apps.googleusercontent.com",
        "refresh_token": "1//token",
        "login_customer_id": "1234567890",  # stond uitgecommentarieerd in template
    })
    text = path.read_text(encoding="utf-8")
    assert 'client_id: "id.apps.googleusercontent.com"' in text
    assert 'refresh_token: "1//token"' in text
    assert 'login_customer_id: "1234567890"' in text
    assert '# login_customer_id' not in text
    assert 'developer_token: "VUL_IN"' in text  # onaangeroerd


# ======================================================================
# queries
# ======================================================================

def test_date_range_clause():
    clause = queries.date_range_clause(30, today=date(2026, 7, 21))
    assert clause == "segments.date BETWEEN '2026-06-21' AND '2026-07-21'"


def test_dated_queries_have_placeholder():
    for q in (queries.CAMPAIGNS, queries.AD_GROUPS, queries.KEYWORDS,
              queries.SEARCH_TERMS, queries.ADS):
        assert "{date_range}" in q
        q.format(date_range="segments.date BETWEEN 'a' AND 'b'")  # mag niet crashen


# ======================================================================
# exporter
# ======================================================================

def _enum(name: str) -> SimpleNamespace:
    return SimpleNamespace(name=name)


def _metrics(**kw) -> SimpleNamespace:
    base = dict(impressions=100, clicks=10, cost_micros=2_500_000,
                conversions=1.5, conversions_value=75.0,
                search_impression_share=0.55,
                search_budget_lost_impression_share=0.1)
    base.update(kw)
    return SimpleNamespace(**base)


def test_campaign_row():
    row = SimpleNamespace(
        campaign=SimpleNamespace(
            id=11, name="Search NL", status=_enum("ENABLED"),
            advertising_channel_type=_enum("SEARCH"),
            bidding_strategy_type=_enum("MAXIMIZE_CONVERSIONS"),
        ),
        campaign_budget=SimpleNamespace(amount_micros=15_000_000),
        metrics=_metrics(),
    )
    d = campaign_row(row)
    assert d["campagne"] == "Search NL"
    assert d["dagbudget_eur"] == 15.0
    assert d["kosten_eur"] == 2.5
    assert d["status"] == "ENABLED"


def test_keyword_and_search_term_rows():
    kw = SimpleNamespace(
        campaign=SimpleNamespace(name="Search NL"),
        ad_group=SimpleNamespace(id=22, name="Warmtepomp"),
        ad_group_criterion=SimpleNamespace(
            criterion_id=333,
            keyword=SimpleNamespace(text="warmtepomp offerte", match_type=_enum("PHRASE")),
            status=_enum("ENABLED"),
            quality_info=SimpleNamespace(quality_score=7),
        ),
        metrics=_metrics(),
    )
    d = keyword_row(kw)
    assert d["zoekwoord"] == "warmtepomp offerte"
    assert d["matchtype"] == "PHRASE"
    assert d["kwaliteitsscore"] == 7

    st = SimpleNamespace(
        campaign=SimpleNamespace(name="Search NL"),
        ad_group=SimpleNamespace(name="Warmtepomp"),
        search_term_view=SimpleNamespace(search_term="warmtepomp gratis",
                                         status=_enum("NONE")),
        metrics=_metrics(),
    )
    assert search_term_row(st)["zoekterm"] == "warmtepomp gratis"


def test_ad_row_joins_rsa_assets():
    row = SimpleNamespace(
        campaign=SimpleNamespace(name="Search NL"),
        ad_group=SimpleNamespace(id=22, name="Warmtepomp"),
        ad_group_ad=SimpleNamespace(
            status=_enum("ENABLED"),
            ad_strength=_enum("GOOD"),
            ad=SimpleNamespace(
                id=44, type_=_enum("RESPONSIVE_SEARCH_AD"),
                final_urls=["https://example.nl"],
                responsive_search_ad=SimpleNamespace(
                    headlines=[SimpleNamespace(text="Kop A"), SimpleNamespace(text="Kop B")],
                    descriptions=[SimpleNamespace(text="Beschrijving A")],
                ),
            ),
        ),
        metrics=_metrics(),
    )
    d = ad_row(row)
    assert d["koppen"] == "Kop A | Kop B"
    assert d["sterkte"] == "GOOD"


def test_negative_keyword_row():
    row = SimpleNamespace(
        campaign=SimpleNamespace(id=11, name="Search NL"),
        campaign_criterion=SimpleNamespace(
            criterion_id=55,
            keyword=SimpleNamespace(text="gratis", match_type=_enum("BROAD")),
        ),
    )
    assert negative_keyword_row(row)["zoekwoord"] == "gratis"


def test_write_csv(tmp_path: Path):
    path = tmp_path / "out.csv"
    n = write_csv(path, [{"a": 1, "b": "x"}, {"a": 2, "b": "y"}])
    assert n == 2
    with path.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert rows[1]["b"] == "y"

    empty = tmp_path / "leeg.csv"
    assert write_csv(empty, []) == 0
    assert "geen gegevens" in empty.read_text(encoding="utf-8")


# ======================================================================
# applier (met een nep-client, zonder google-ads)
# ======================================================================

class FakeClient:
    """Minimale stand-in voor AdsClient in dry-run-tests."""
    customer_id = "1234567890"

    def search_one(self, query: str):
        if "FROM ad_group_criterion" in query:
            return SimpleNamespace(ad_group_criterion=SimpleNamespace(
                status=_enum("ENABLED"),
                keyword=SimpleNamespace(text="warmtepomp prijs"),
            ))
        if "FROM campaign" in query:
            return SimpleNamespace(
                campaign=SimpleNamespace(name="Search NL", status=_enum("ENABLED")),
                campaign_budget=SimpleNamespace(
                    resource_name="customers/1/campaignBudgets/9",
                    amount_micros=10_000_000,
                ),
            )
        return None


def test_apply_dry_run_changes_nothing(capsys):
    from google_ads_team.applier import apply_plan

    result = apply_plan(FakeClient(), _valid_plan(), dry_run=True)
    assert result.done == 0 and result.failed == 0
    assert result.skipped == 4
    assert result.entries == []
    out = capsys.readouterr().out
    assert "dry-run" in out
    assert "€10.00" in out  # huidige budget wordt getoond


def test_apply_asks_and_respects_no(capsys):
    from google_ads_team.applier import apply_plan

    answers = iter(["n", "s"])
    result = apply_plan(FakeClient(), _valid_plan(), ask=lambda _: next(answers))
    # eerste actie geweigerd, daarna gestopt: niets uitgevoerd
    assert result.done == 0
    assert result.skipped == 4


def test_rollback_log_roundtrip():
    from google_ads_team.applier import rollback_log_json
    from google_ads_team.models import RollbackEntry

    entry = RollbackEntry(
        action={"type": "pause_campaign", "campaign_id": 1},
        inverse={"type": "set_campaign_status", "resource_name": "rn",
                 "status": "ENABLED"},
        resource_name="rn",
    )
    data = json.loads(rollback_log_json("1234567890", [entry], "2026-07-21T12:00:00+00:00"))
    assert data["customer_id"] == "1234567890"
    assert data["executed"][0]["inverse"]["status"] == "ENABLED"


# ======================================================================
# cli
# ======================================================================

def test_cli_setup_writes_template(tmp_path: Path, capsys):
    from google_ads_team.cli import main

    out = tmp_path / "google-ads.yaml"
    assert main(["setup", "--out", str(out)]) == 0
    assert "developer_token" in out.read_text(encoding="utf-8")
    # tweede keer zonder --force: niet overschrijven
    assert main(["setup", "--out", str(out)]) == 0
    assert "bestaat al" in capsys.readouterr().out


def test_cli_apply_rejects_invalid_plan(tmp_path: Path, capsys):
    from google_ads_team.cli import main

    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"customer_id": "123", "actions": [{"type": "onzin"}]}),
                    encoding="utf-8")
    assert main(["apply", str(plan)]) == 2
    assert "ongeldig" in capsys.readouterr().err


def test_cli_check_without_credentials_fails_cleanly(tmp_path: Path, monkeypatch, capsys):
    from google_ads_team.cli import main

    monkeypatch.chdir(tmp_path)  # geen google-ads.yaml in cwd
    monkeypatch.delenv("GOOGLE_ADS_CONFIGURATION_FILE_PATH", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    rc = main(["check", "--customer", "123-456-7890"])
    assert rc == 1
    err = capsys.readouterr().err
    # geen google-ads geïnstalleerd óf geen credentials: beide zijn nette fouten
    assert "google-ads" in err or "credentials" in err.lower()
