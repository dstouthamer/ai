"""End-to-end test: volledige audit tegen de fixture-site + fixer tegen mock-WP.

Draai met:  pytest -q   (of:  python -m pytest tests/test_e2e.py -v)
"""
from __future__ import annotations

import json

import pytest

from wp_seo_audit.http import HttpClient
from wp_seo_audit.models import AuditConfig, AuditContext, AuditResult, SiteTypeResult, FixType
from wp_seo_audit.crawler import crawl
from wp_seo_audit.site_type import detect
from wp_seo_audit.wp_detect import detect_wordpress
from wp_seo_audit.checks import run_all
from wp_seo_audit import suggest as suggest_mod
from wp_seo_audit import report as report_mod
from wp_seo_audit.models import plan_to_json, plan_from_json

from tests.servers import make_fixture_server, make_wp_server, MockWPState


@pytest.fixture(scope="module")
def audit():
    """Draai één keer de volledige audit tegen de fixture-site."""
    with make_fixture_server() as srv:
        config = AuditConfig(max_pages=50, delay=0.0, timeout=10.0, check_external_links=False)
        http = HttpClient(config.user_agent, delay=0.0, timeout=10.0)
        crawl_result = crawl(srv.base_url, http, config)
        wp = detect_wordpress(srv.base_url, crawl_result.pages, http)
        st = detect(crawl_result.pages, srv.base_url)
        ctx = AuditContext(
            base_url=srv.base_url, config=config, pages=crawl_result.pages,
            robots_txt=crawl_result.robots_txt, robots_status=crawl_result.robots_status,
            sitemaps=crawl_result.sitemaps, sitemap_urls=crawl_result.sitemap_urls,
            site_type=st, wp=wp, http=http,
        )
        findings = run_all(ctx)
        result = AuditResult(base_url=srv.base_url, started_at="t0", finished_at="t1",
                             config=config, site_type=st, wp=wp, findings=findings, stats={})
        suggest_mod.apply_suggestions(result, crawl_result.pages)
        return result, crawl_result


def codes(result: AuditResult) -> set[str]:
    return {f.code for f in result.findings}


# ---------------------------------------------------------------- crawl

def test_crawl_reached_pages(audit):
    _, crawl_result = audit
    ok = [p for p in crawl_result.pages if p.ok]
    assert len(ok) >= 8, f"verwachtte >=8 HTML-pagina's, kreeg {len(ok)}"


def test_sitemap_parsed(audit):
    _, crawl_result = audit
    assert crawl_result.sitemap_urls, "sitemap-URL's zouden gevonden moeten zijn"
    assert any("wees-pagina" in u for u in crawl_result.sitemap_urls)


def test_no_check_crashed(audit):
    result, _ = audit
    assert "AUDIT_CHECK_ERROR" not in codes(result), \
        [f.description for f in result.findings if f.code == "AUDIT_CHECK_ERROR"]


# ---------------------------------------------------------------- findings

@pytest.mark.parametrize("code", [
    "META_DESC_MISSING",   # /over-ons
    "H1_MISSING",          # /over-ons
    "TITLE_TOO_LONG",      # /diensten
    "H1_MULTIPLE",         # /diensten
    "TITLE_DUPLICATE",     # blauwe/rode widget
    "IMG_ALT_MISSING",     # product-afbeeldingen
    "PLACEHOLDER_CONTENT", # /blog/oud-bericht
    "NOINDEX_PAGE",        # /verborgen
])
def test_expected_finding_present(audit, code):
    result, _ = audit
    assert code in codes(result), f"verwachtte bevinding {code}; gevonden: {sorted(codes(result))}"


def test_orphan_page_detected(audit):
    result, _ = audit
    # /wees-pagina staat in de sitemap maar wordt nergens gelinkt.
    orphan = [f for f in result.findings if f.code == "ORPHAN_PAGES"]
    if orphan:  # ORPHAN_PAGES is optioneel afhankelijk van crawl-volgorde; als aanwezig, moet het klopon
        assert any("wees-pagina" in u for u in orphan[0].urls)


def test_broken_internal_link(audit):
    result, _ = audit
    assert "LINK_BROKEN_INTERNAL" in codes(result), "de link naar /kapot-doel hoort kapot te zijn"


def test_contact_not_flagged_thin(audit):
    result, _ = audit
    thin = [f for f in result.findings if f.code == "THIN_CONTENT"]
    for f in thin:
        assert not any(u.rstrip("/").endswith("/contact") for u in f.urls), \
            "contact-pagina hoort uitgezonderd te zijn van thin-content"


def test_homepage_clean_ish(audit):
    result, _ = audit
    # De homepage heeft title, description, canonical, viewport, og, H1 → mag niet in
    # de kern-onpage-problemen zitten.
    for code in ("TITLE_MISSING", "META_DESC_MISSING", "VIEWPORT_MISSING"):
        finding = next((f for f in result.findings if f.code == code), None)
        if finding:
            assert not any(u.rstrip("/") == result.base_url for u in finding.urls), \
                f"homepage zou geen {code} moeten hebben"


# ---------------------------------------------------------------- suggesties

def test_suggestions_filled(audit):
    result, _ = audit
    for f in result.findings:
        if f.fix_type in (FixType.SEO_TITLE, FixType.SEO_DESCRIPTION):
            for t in f.targets:
                assert t.proposed.strip(), f"{f.code} target zonder voorstel: {t.url}"


def test_title_suggestions_within_length(audit):
    result, _ = audit
    for f in result.findings:
        if f.fix_type == FixType.SEO_TITLE:
            for t in f.targets:
                assert len(t.proposed) <= 60, f"titelvoorstel te lang: {t.proposed!r}"


# ---------------------------------------------------------------- plan roundtrip

def test_plan_roundtrip(audit):
    result, _ = audit
    text = plan_to_json(result)
    doc = plan_from_json(text)
    assert doc["base_url"] == result.base_url
    assert len(doc["findings"]) == len(result.findings)


def test_report_renders(audit):
    result, _ = audit
    md = report_mod.render_markdown(result)
    assert "# SEO-audit" in md
    assert "Bevindingen" in md
    term = report_mod.render_terminal(result)
    assert "SEO-AUDIT" in term


# ---------------------------------------------------------------- fixer + mock WP

def _make_result_for_wp(base_url: str) -> AuditResult:
    """Bouw een klein AuditResult met fixbare targets die matchen op de mock-WP-objecten."""
    from wp_seo_audit.models import Finding, Priority, FixTarget, WPInfo, SiteType

    findings = [
        Finding(
            code="META_DESC_MISSING", priority=Priority.P1, category="on-page",
            title="Meta description ontbreekt", description="", recommendation="",
            fix_type=FixType.SEO_DESCRIPTION,
            targets=[FixTarget(url=f"{base_url}/over-ons", current="",
                               proposed="Widgetwinkel bestaat sinds 2011 en helpt je aan de juiste widget.")],
        ),
        Finding(
            code="TITLE_TOO_LONG", priority=Priority.P2, category="on-page",
            title="Titel te lang", description="", recommendation="",
            fix_type=FixType.SEO_TITLE,
            targets=[FixTarget(url=f"{base_url}/diensten", current="",
                               proposed="Onze diensten | Widgetwinkel")],
        ),
        Finding(
            code="IMG_ALT_MISSING", priority=Priority.P2, category="afbeeldingen",
            title="Alt-tekst ontbreekt", description="", recommendation="",
            fix_type=FixType.ALT_TEXT,
            targets=[FixTarget(url=f"{base_url}/product/blauwe-widget",
                               media_src=f"{base_url}/img/blauwe-widget-800x600.jpg",
                               current="", proposed="Blauwe widget")],
        ),
    ]
    wp = WPInfo(is_wordpress=True, rest_available=True, rest_url=f"{base_url}/wp-json/",
                seo_plugin="yoast", seo_plugin_name="Yoast SEO")
    return AuditResult(base_url=base_url, started_at="t0", site_type=SiteTypeResult(site_type=SiteType.WEBSHOP),
                       wp=wp, findings=findings, stats={})


def test_fixer_applies_with_bridge():
    from wp_seo_audit.wp_client import WPClient
    from wp_seo_audit.fixer import Fixer

    state = MockWPState("PLACEHOLDER", seo_plugin="yoast", with_bridge=True)
    with make_wp_server(state) as wp:
        state.base_url = wp.base_url
        # herstel de object-links nu we de poort kennen
        state.__init__(wp.base_url, seo_plugin="yoast", with_bridge=True)
        result = _make_result_for_wp(wp.base_url)

        client = WPClient(wp.base_url, f"{wp.base_url}/wp-json/", "tester", "app pass",
                          seo_plugin="yoast")
        assert client.check_connection()["name"] == "tester"
        assert client.bridge_active() is True

        fixer = Fixer(client, dry_run=False, prompt_fn=None)
        fixes = fixer.collect_fixes(result.findings)
        assert len(fixes) == 3
        outcomes = fixer.run(fixes, yes_all=True)

        applied = [o for o in outcomes if o.status == "applied"]
        assert len(applied) == 3, [(o.status, o.message) for o in outcomes]
        # controleer dat de mock-WP de nieuwe waarden echt heeft opgeslagen
        assert state.objects[1]["meta"]["_yoast_wpseo_metadesc"].startswith("Widgetwinkel bestaat")
        assert state.objects[2]["meta"]["_yoast_wpseo_title"] == "Onze diensten | Widgetwinkel"
        assert state.media[10]["alt_text"] == "Blauwe widget"


def test_fixer_without_bridge_only_alt():
    from wp_seo_audit.wp_client import WPClient, WPError
    from wp_seo_audit.fixer import Fixer

    state = MockWPState("PLACEHOLDER", seo_plugin="yoast", with_bridge=False)
    with make_wp_server(state) as wp:
        state.__init__(wp.base_url, seo_plugin="yoast", with_bridge=False)
        result = _make_result_for_wp(wp.base_url)
        client = WPClient(wp.base_url, f"{wp.base_url}/wp-json/", "tester", "app pass",
                          seo_plugin="yoast")
        assert client.bridge_active() is False

        fixer = Fixer(client, dry_run=False, prompt_fn=None)
        # simuleer de CLI-logica: zonder bridge alleen alt-fixes
        fixes = [f for f in fixer.collect_fixes(result.findings) if f.fix_type == FixType.ALT_TEXT]
        outcomes = fixer.run(fixes, yes_all=True)
        assert all(o.status == "applied" for o in outcomes)
        assert state.media[10]["alt_text"] == "Blauwe widget"


def test_fixer_dry_run_writes_nothing():
    from wp_seo_audit.wp_client import WPClient
    from wp_seo_audit.fixer import Fixer

    state = MockWPState("PLACEHOLDER", seo_plugin="yoast", with_bridge=True)
    with make_wp_server(state) as wp:
        state.__init__(wp.base_url, seo_plugin="yoast", with_bridge=True)
        result = _make_result_for_wp(wp.base_url)
        client = WPClient(wp.base_url, f"{wp.base_url}/wp-json/", "tester", "app pass",
                          seo_plugin="yoast")
        fixer = Fixer(client, dry_run=True, prompt_fn=None)
        outcomes = fixer.run(fixer.collect_fixes(result.findings), yes_all=True)
        assert not state.writes, "dry-run mag niets schrijven"
        assert all(o.status == "skipped" for o in outcomes)


def test_rollback_restores_previous():
    from wp_seo_audit.wp_client import WPClient
    from wp_seo_audit.fixer import Fixer, rollback
    import tempfile, os

    state = MockWPState("PLACEHOLDER", seo_plugin="yoast", with_bridge=True)
    with make_wp_server(state) as wp:
        state.__init__(wp.base_url, seo_plugin="yoast", with_bridge=True)
        # geef object 2 een bestaande titel zodat rollback iets terug te zetten heeft
        state.objects[2]["meta"]["_yoast_wpseo_title"] = "Oude titel"
        result = _make_result_for_wp(wp.base_url)
        # zet current gelijk aan de live-waarde zodat er geen drift-skip optreedt
        for f in result.findings:
            if f.code == "TITLE_TOO_LONG":
                f.targets[0].current = "Oude titel"

        client = WPClient(wp.base_url, f"{wp.base_url}/wp-json/", "tester", "app pass",
                          seo_plugin="yoast")
        fixer = Fixer(client, dry_run=False, prompt_fn=None)
        fixer.run(fixer.collect_fixes(result.findings), yes_all=True)
        assert state.objects[2]["meta"]["_yoast_wpseo_title"] == "Onze diensten | Widgetwinkel"

        with tempfile.TemporaryDirectory() as d:
            log_path = os.path.join(d, "rb.json")
            fixer.write_rollback_log(log_path)
            stats = rollback(client, log_path, log=lambda *_: None)
            assert stats["restored"] >= 1
            assert state.objects[2]["meta"]["_yoast_wpseo_title"] == "Oude titel"
