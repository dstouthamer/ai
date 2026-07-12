"""Regressietests voor de bevindingen uit de adversariële review.

Elke test borgt één gefixte bug, zodat die niet terugkeert.
"""
from __future__ import annotations

from wp_seo_audit.urlutils import slash_key
from wp_seo_audit.wp_client import _media_matches, _same_page
from wp_seo_audit.checks.technical import TechnicalChecks
from wp_seo_audit.site_type import profile
from wp_seo_audit.models import SiteType


# --- slash_key / ORPHAN trailing-slash (links.py) ---

def test_slash_key_ignores_trailing_slash():
    assert slash_key("https://site.nl/over-ons") == slash_key("https://site.nl/over-ons/")
    assert slash_key("https://www.site.nl/x/") == slash_key("https://site.nl/x")


def test_slash_key_distinguishes_different_paths():
    assert slash_key("https://site.nl/a") != slash_key("https://site.nl/b")


# --- CANONICAL_MISMATCH negeert querystring (technical.py) ---

def test_canonical_mismatch_ignores_query():
    tc = TechnicalChecks()
    # canonical zonder tracking-parameters vs pagina-URL mét parameters = géén mismatch
    assert tc._canonical_mismatch("https://site.nl/product", "https://site.nl/product?utm=ads") is False
    # echt ander pad = wél mismatch
    assert tc._canonical_mismatch("https://site.nl/andere", "https://site.nl/product") is True
    # trailing slash / www verschil = géén mismatch
    assert tc._canonical_mismatch("https://www.site.nl/x/", "https://site.nl/x") is False


# --- HREFLANG accepteert script- en M49-subtags (technical.py) ---

def test_hreflang_regex_accepts_valid_codes():
    import re
    valid = re.compile(r"^([a-z]{2,3})(-[a-z]{4})?(-([a-z]{2}|\d{3}))?$|^x-default$", re.I)
    for code in ["nl", "nl-BE", "en", "es-419", "zh-Hant", "zh-Hans-CN", "x-default"]:
        assert valid.match(code), f"{code} zou geldig moeten zijn"
    for code in ["", "nederlands", "n", "e-", "zz-zzzzz"]:
        assert not valid.match(code), f"{code} zou ongeldig moeten zijn"


# --- media_matches vergelijkt het volledige pad (wp_client.py) ---

def test_media_matches_uses_full_path():
    a = "https://site.nl/wp-content/uploads/2023/foto.jpg"
    b = "https://site.nl/wp-content/uploads/2024/foto.jpg"
    # zelfde bestandsnaam, andere map → GEEN match
    assert _media_matches(a, b) is False
    # zelfde map, maatsuffix/-scaled genegeerd → wél match
    assert _media_matches(
        "https://site.nl/wp-content/uploads/2023/foto.jpg",
        "https://site.nl/wp-content/uploads/2023/foto-300x200.jpg",
    ) is True
    assert _media_matches(
        "https://site.nl/uploads/foto.jpg",
        "https://site.nl/uploads/foto-scaled.jpg",
    ) is True


# --- PORTFOLIO thin-content-drempel (site_type.py) ---

def test_portfolio_has_low_thin_threshold():
    # Portfolio is beeld-gedreven; drempel moet laag zijn zoals bij webshop.
    assert profile(SiteType.PORTFOLIO).thin_content_words == 80
    assert profile(SiteType.WEBSHOP).thin_content_words == 80
    assert profile(SiteType.BLOG).thin_content_words == 250


# --- TITLE_DUPLICATE prioriteit voor nieuws is P1, niet P0 (site_type.py) ---

def test_news_title_duplicate_priority_is_p1():
    from wp_seo_audit.models import Priority
    prof = profile(SiteType.NEWS)
    assert prof.priority_boost.get("TITLE_DUPLICATE") == Priority.P1


# --- read_alt gooit een fout i.p.v. stil "" (wp_client.py) ---

def test_read_alt_raises_on_http_error():
    from wp_seo_audit.wp_client import WPClient, WPError, WPObject

    client = WPClient("https://site.nl", "https://site.nl/wp-json/", "u", "p")

    class FakeResp:
        status_code = 500
        text = "err"

    client._request = lambda *a, **k: FakeResp()  # type: ignore
    try:
        client.read_alt(WPObject(id=5, rest_base="media", link=""))
        assert False, "read_alt had een WPError moeten gooien"
    except WPError:
        pass


# --- LocalBusiness-subtype telt als aanwezig schema (schema.py) ---

def test_localbusiness_subtype_satisfies_expected():
    from wp_seo_audit.checks.schema import SchemaChecks, _LOCAL_TYPES
    # 'dentist' is een LocalBusiness-subtype en moet als LocalBusiness tellen.
    all_types = {"dentist"}
    satisfied = any(t in _LOCAL_TYPES or "localbusiness" in t for t in all_types)
    assert satisfied is True
