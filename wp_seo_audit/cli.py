"""Command-line interface voor wp-seo-audit.

Subcommando's:
  audit <url>        crawlt de site, draait de checks en schrijft rapport + plan
  fix <plan.json>    voert (na goedkeuring) de fixes uit via de WordPress REST API
  bridge             schrijft de bridge-plugin en installatie-instructies weg
  rollback <log>     draait een eerdere fix-run terug
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys
from datetime import datetime, timezone

from . import __version__
from .models import (
    AuditConfig,
    AuditContext,
    AuditResult,
    FixType,
    SiteType,
    plan_from_json,
    plan_to_json,
)
from .urlutils import host_of, normalize_base


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")


def _eprint(*a, **k):
    print(*a, file=sys.stderr, **k)


# ======================================================================
# audit
# ======================================================================

def cmd_audit(args: argparse.Namespace) -> int:
    from .http import HttpClient
    from .crawler import crawl
    from .site_type import detect
    from .wp_detect import detect_wordpress
    from .checks import run_all
    from .models import SiteTypeResult
    from . import report as report_mod
    from . import suggest as suggest_mod

    base_url = normalize_base(args.url)
    config = AuditConfig(
        max_pages=args.max_pages,
        delay=args.delay,
        timeout=args.timeout,
        respect_robots=not args.ignore_robots,
        check_external_links=not args.no_external,
        site_type_override=_parse_site_type(args.site_type),
        ai_suggest=args.ai_suggest,
    )

    print(f"→ SEO-audit van {base_url}")
    print(f"  (max {config.max_pages} pagina's, {config.delay}s tussen requests)")
    http = HttpClient(config.user_agent, delay=config.delay, timeout=config.timeout)

    def progress(msg: str) -> None:
        if not args.quiet:
            _eprint(f"  {msg}")

    print("• Crawlen…")
    crawl_result = crawl(base_url, http, config, on_progress=progress)
    if not any(p.ok for p in crawl_result.pages):
        _eprint("✗ Geen enkele pagina kon worden opgehaald. Klopt de URL en is de site bereikbaar?")
        first_err = next((p.error for p in crawl_result.pages if p.error), "")
        if first_err:
            _eprint(f"  Foutdetail: {first_err}")
        return 2

    print(f"• {len(crawl_result.pages)} pagina's opgehaald. WordPress detecteren…")
    wp = detect_wordpress(base_url, crawl_result.pages, http)

    print("• Sitetype bepalen…")
    if config.site_type_override is not None:
        site_type = SiteTypeResult(site_type=config.site_type_override, confidence=1.0, overridden=True,
                                   signals=[f"Handmatig opgegeven als '{config.site_type_override.value}'."])
    else:
        site_type = detect(crawl_result.pages, base_url)

    ctx = AuditContext(
        base_url=base_url,
        config=config,
        pages=crawl_result.pages,
        robots_txt=crawl_result.robots_txt,
        robots_status=crawl_result.robots_status,
        sitemaps=crawl_result.sitemaps,
        sitemap_urls=crawl_result.sitemap_urls,
        site_type=site_type,
        wp=wp,
        http=http,
    )

    print("• Checks draaien…")
    findings = run_all(ctx, on_progress=lambda name: progress(f"check: {name}"))

    result = AuditResult(
        base_url=base_url,
        started_at=_now_iso(),
        finished_at=_now_iso(),
        config=config,
        site_type=site_type,
        wp=wp,
        findings=findings,
        stats=_build_stats(crawl_result),
    )

    # Tekstvoorstellen invullen.
    print("• Tekstvoorstellen genereren…")
    suggest_mod.apply_suggestions(result, crawl_result.pages)
    if config.ai_suggest:
        from . import ai_suggest
        used = ai_suggest.enhance_with_ai(result, crawl_result.pages, log=lambda m: _eprint("  " + m))
        if used:
            print("  ✓ Voorstellen verbeterd met Claude.")

    # Uitvoer.
    print(report_mod.render_terminal(result))

    out_dir = args.out_dir or "."
    os.makedirs(out_dir, exist_ok=True)
    host = host_of(base_url).replace(":", "_")
    md_path = os.path.join(out_dir, f"audit-{host}-{_stamp()}.md")
    plan_path = os.path.join(out_dir, f"plan-{host}-{_stamp()}.json")
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write(report_mod.render_markdown(result))
    with open(plan_path, "w", encoding="utf-8") as fh:
        fh.write(plan_to_json(result))

    print("")
    print(f"📄 Rapport : {md_path}")
    print(f"🗂  Plan    : {plan_path}")
    n_fix = sum(1 for f in result.findings if f.fixable)
    if n_fix and result.wp.is_wordpress:
        print("")
        print(f"→ {n_fix} bevinding(en) kunnen automatisch worden opgelost. Volgende stap:")
        if result.wp.seo_plugin and result.wp.seo_plugin != "aioseo":
            print(f"    wp-seo-audit bridge            # eenmalig: maak SEO-meta REST-schrijfbaar")
        print(f"    wp-seo-audit fix {plan_path}")
    return 0


def _build_stats(crawl_result) -> dict:
    from statistics import median

    pages = crawl_result.pages
    html = [p for p in pages if p.ok]
    errors = [p for p in pages if p.status == 0]
    redirects = [p for p in pages if p.redirect_chain]
    status_codes: dict[str, int] = {}
    for p in pages:
        status_codes[str(p.status)] = status_codes.get(str(p.status), 0) + 1
    times = [p.fetch_time_ms for p in html if p.fetch_time_ms]
    stats = {
        "pages_crawled": len(pages),
        "html_pages": len(html),
        "errors": len(errors),
        "redirects": len(redirects),
        "sitemaps": len(crawl_result.sitemaps),
        "sitemap_urls": len(crawl_result.sitemap_urls),
        "status_codes": status_codes,
    }
    if times:
        stats["avg_response_ms"] = round(sum(times) / len(times))
        stats["median_response_ms"] = round(median(times))
    return stats


def _parse_site_type(value):
    if not value:
        return None
    aliases = {
        "webshop": SiteType.WEBSHOP, "shop": SiteType.WEBSHOP, "ecommerce": SiteType.WEBSHOP,
        "lead": SiteType.LEADGEN, "leadgen": SiteType.LEADGEN, "lead-generatie": SiteType.LEADGEN,
        "lokaal": SiteType.LOCAL, "local": SiteType.LOCAL, "lokaal-bedrijf": SiteType.LOCAL,
        "blog": SiteType.BLOG, "portfolio": SiteType.PORTFOLIO,
        "nieuws": SiteType.NEWS, "news": SiteType.NEWS,
        "saas": SiteType.SAAS, "algemeen": SiteType.GENERIC, "generic": SiteType.GENERIC,
    }
    key = value.strip().lower()
    if key not in aliases:
        raise SystemExit(f"Onbekend sitetype '{value}'. Kies uit: {', '.join(sorted(set(aliases)))}.")
    return aliases[key]


# ======================================================================
# bridge
# ======================================================================

def cmd_bridge(args: argparse.Namespace) -> int:
    from . import bridge as bridge_mod

    out_dir = args.out_dir or "."
    os.makedirs(out_dir, exist_ok=True)
    php_path = os.path.join(out_dir, "wp-seo-audit-bridge.php")
    txt_path = os.path.join(out_dir, "BRIDGE-INSTALLATIE.txt")
    with open(php_path, "w", encoding="utf-8") as fh:
        fh.write(bridge_mod.render_plugin())
    with open(txt_path, "w", encoding="utf-8") as fh:
        fh.write(bridge_mod.INSTALL_INSTRUCTIONS)
    print("Bridge-plugin gegenereerd:")
    print(f"  📦 Plugin       : {php_path}")
    print(f"  📖 Instructies  : {txt_path}")
    print("")
    print(bridge_mod.INSTALL_INSTRUCTIONS)
    return 0


# ======================================================================
# fix
# ======================================================================

def cmd_fix(args: argparse.Namespace) -> int:
    from .wp_client import WPClient, WPError
    from .fixer import Fixer
    from .models import WPInfo

    try:
        with open(args.plan, encoding="utf-8") as fh:
            doc = plan_from_json(fh.read())
    except FileNotFoundError:
        _eprint(f"✗ Planbestand niet gevonden: {args.plan}")
        return 2
    except ValueError as e:
        _eprint(f"✗ {e}")
        return 2

    base_url = doc["base_url"]
    wp = WPInfo.from_dict(doc.get("wp", {}))
    findings = doc["findings"]

    if not wp.is_wordpress:
        _eprint("✗ Dit plan is niet van een WordPress-site; automatische fixes zijn niet mogelijk.")
        return 2
    rest_url = wp.rest_url or (base_url.rstrip("/") + "/wp-json/")

    # Credentials.
    username = args.user or os.environ.get("WP_USER") or input("WordPress-gebruikersnaam: ").strip()
    app_password = (
        args.app_password
        or os.environ.get("WP_APP_PASSWORD")
        or getpass.getpass("Application Password (Gebruikers → Profiel → Applicatiewachtwoorden): ").strip()
    )
    if not username or not app_password:
        _eprint("✗ Zonder gebruikersnaam en Application Password kan er niet worden geschreven.")
        return 2

    client = WPClient(
        base_url=base_url,
        rest_url=rest_url,
        username=username,
        app_password=app_password,
        seo_plugin=wp.seo_plugin,
        verify_tls=not args.insecure,
    )

    # Verbinding + bridge controleren.
    print(f"→ Verbinden met {base_url}…")
    try:
        me = client.check_connection()
    except WPError as e:
        _eprint(f"✗ {e}")
        return 2
    print(f"  ✓ Ingelogd als '{me.get('name', username)}'.")

    needs_bridge = any(
        f.fix_type in (FixType.SEO_TITLE, FixType.SEO_DESCRIPTION) and f.fixable for f in findings
    )
    bridge_ok = client.bridge_active()
    if needs_bridge:
        if bridge_ok:
            print("  ✓ Bridge-plugin actief; SEO-title/description zijn schrijfbaar.")
        else:
            _eprint("  ! Bridge-plugin niet actief. SEO-title/description kunnen dan niet worden geschreven.")
            _eprint("    Draai eerst `wp-seo-audit bridge` en installeer de plugin, of ga door met alleen alt-teksten.")
            if wp.seo_plugin == "aioseo":
                _eprint("    Let op: All in One SEO slaat SEO-meta niet REST-schrijfbaar op; die fixes worden overgeslagen.")

    fixer = Fixer(
        client,
        dry_run=args.dry_run,
        prompt_fn=None if (args.yes_all or args.dry_run) else _interactive_prompt,
    )
    fixes = fixer.collect_fixes(findings)
    if needs_bridge and not bridge_ok:
        fixes = [f for f in fixes if f.fix_type == FixType.ALT_TEXT]

    if not fixes:
        print("Er zijn geen automatisch uitvoerbare fixes met een voorstel. Klaar.")
        return 0

    if args.check:
        print(f"\nControle voltooid. {len(fixes)} fix(es) staan klaar. "
              f"Draai zonder --check om ze uit te voeren.")
        return 0

    print(f"\n{len(fixes)} fix(es) klaar." + ("  (DRY-RUN: er wordt niets geschreven)" if args.dry_run else ""))
    if args.yes_all and not args.dry_run:
        print("--yes-all: alle voorstellen worden zonder verdere vraag toegepast (drift wordt wél overgeslagen).")

    outcomes = fixer.run(fixes, yes_all=args.yes_all)
    _print_fix_summary(outcomes)

    if not args.dry_run:
        rb_path = os.path.join(args.out_dir or ".", f"rollback-{host_of(base_url)}-{_stamp()}.json")
        written = fixer.write_rollback_log(rb_path)
        if written:
            print(f"\n↩  Rollback-log: {written}")
            print(f"   Terugdraaien kan met:  wp-seo-audit rollback {written}")
    return 0


def _interactive_prompt(fix, live):
    from .urlutils import display_url

    print("\n" + "─" * 68)
    kind = {
        FixType.SEO_TITLE: "SEO-title",
        FixType.SEO_DESCRIPTION: "Meta description",
        FixType.ALT_TEXT: "Alt-tekst",
    }.get(fix.fix_type, str(fix.fix_type))
    print(f"  {kind}  ·  {display_url(fix.url, 80)}")
    if fix.media_src:
        print(f"  afbeelding: {display_url(fix.media_src, 80)}")
    print(f"  nu   : {live!r}" if live else "  nu   : (leeg)")
    print(f"  wordt: {fix.proposed!r}")
    while True:
        ans = input("  Toepassen? [j]a / [n]ee / [a]lles / [b]ewerk / [s]top / [q]uit: ").strip().lower()
        if ans in ("j", "n", "a", "b", "s", "q", ""):
            ans = ans or "n"
            if ans == "b":
                edited = input("  Nieuwe waarde: ").strip()
                return ("b", edited)
            return (ans, "")
        print("  Onbekende keuze.")


def _print_fix_summary(outcomes) -> None:
    from collections import Counter

    c = Counter(o.status for o in outcomes)
    print("\n" + "═" * 68)
    print("  RESULTAAT")
    labels = {
        "applied": "toegepast", "skipped": "overgeslagen", "unchanged": "al correct",
        "failed": "mislukt", "unresolved": "pagina niet gevonden", "drifted-skip": "gewijzigd sinds audit (overgeslagen)",
    }
    for status, label in labels.items():
        if c.get(status):
            print(f"    {label:38s}: {c[status]}")
    print("═" * 68)
    for o in outcomes:
        if o.status in ("failed", "unresolved"):
            print(f"  ⚠ {o.fix.finding_code} · {o.fix.url}\n     {o.message}")


# ======================================================================
# rollback
# ======================================================================

def cmd_rollback(args: argparse.Namespace) -> int:
    import json

    from .wp_client import WPClient, WPError

    try:
        with open(args.log, encoding="utf-8") as fh:
            doc = json.load(fh)
    except FileNotFoundError:
        _eprint(f"✗ Rollback-log niet gevonden: {args.log}")
        return 2

    base_url = doc.get("base_url", "")
    rest_url = base_url.rstrip("/") + "/wp-json/"
    username = args.user or os.environ.get("WP_USER") or input("WordPress-gebruikersnaam: ").strip()
    app_password = (
        args.app_password or os.environ.get("WP_APP_PASSWORD")
        or getpass.getpass("Application Password: ").strip()
    )
    client = WPClient(
        base_url=base_url, rest_url=rest_url, username=username, app_password=app_password,
        seo_plugin=doc.get("seo_plugin", ""), verify_tls=not args.insecure,
    )
    try:
        client.check_connection()
    except WPError as e:
        _eprint(f"✗ {e}")
        return 2

    from .fixer import rollback as do_rollback

    n = len(doc.get("entries", []))
    print(f"→ {n} wijziging(en) terugdraaien op {base_url}…")
    try:
        stats = do_rollback(client, args.log, log=print)
    except WPError as e:
        _eprint(f"✗ {e}")
        return 2
    print(f"\nKlaar: {stats['restored']} hersteld, {stats['failed']} mislukt.")
    return 0


# ======================================================================
# argparse
# ======================================================================

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="wp-seo-audit",
        description="SEO-audit voor WordPress-sites, met geprioriteerd verbeterplan en "
                    "automatische fixes via de REST API (na goedkeuring).",
    )
    p.add_argument("--version", action="version", version=f"wp-seo-audit {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    # audit
    a = sub.add_parser("audit", help="crawl de site en genereer rapport + verbeterplan")
    a.add_argument("url", help="start-URL, bijv. https://voorbeeld.nl")
    a.add_argument("--max-pages", type=int, default=150, help="maximaal aantal pagina's (standaard 150)")
    a.add_argument("--delay", type=float, default=0.5, help="seconden tussen requests (standaard 0.5)")
    a.add_argument("--timeout", type=float, default=15.0, help="request-timeout in seconden")
    a.add_argument("--site-type", default=None,
                   help="forceer sitetype (webshop, lead-generatie, lokaal-bedrijf, blog, portfolio, nieuws, saas)")
    a.add_argument("--ignore-robots", action="store_true", help="negeer robots.txt tijdens het crawlen")
    a.add_argument("--no-external", action="store_true", help="controleer geen externe links")
    a.add_argument("--ai-suggest", action="store_true",
                   help="verbeter tekstvoorstellen met de Claude API (vereist ANTHROPIC_API_KEY)")
    a.add_argument("--out-dir", default=".", help="map voor rapport en plan (standaard huidige map)")
    a.add_argument("--quiet", action="store_true", help="toon geen per-pagina voortgang")
    a.set_defaults(func=cmd_audit)

    # bridge
    b = sub.add_parser("bridge", help="genereer de WordPress bridge-plugin voor SEO-meta")
    b.add_argument("--out-dir", default=".", help="map voor de plugin (standaard huidige map)")
    b.set_defaults(func=cmd_bridge)

    # fix
    f = sub.add_parser("fix", help="voer de fixes uit een plan uit via de WordPress REST API")
    f.add_argument("plan", help="pad naar het plan-JSON uit `audit`")
    f.add_argument("--user", default=None, help="WordPress-gebruikersnaam (of env WP_USER)")
    f.add_argument("--app-password", default=None, help="Application Password (of env WP_APP_PASSWORD)")
    f.add_argument("--yes-all", action="store_true", help="alle voorstellen toepassen zonder per stuk te vragen")
    f.add_argument("--dry-run", action="store_true", help="toon wat er zou gebeuren, schrijf niets")
    f.add_argument("--check", action="store_true", help="controleer alleen verbinding/bridge en tel de fixes")
    f.add_argument("--insecure", action="store_true", help="TLS-certificaat niet verifiëren (afgeraden)")
    f.add_argument("--out-dir", default=".", help="map voor het rollback-log")
    f.set_defaults(func=cmd_fix)

    # rollback
    r = sub.add_parser("rollback", help="draai een eerdere fix-run terug")
    r.add_argument("log", help="pad naar het rollback-log-JSON")
    r.add_argument("--user", default=None)
    r.add_argument("--app-password", default=None)
    r.add_argument("--insecure", action="store_true")
    r.set_defaults(func=cmd_rollback)

    return p


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        _eprint("\nAfgebroken.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
