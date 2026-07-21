"""Command-line interface voor google-ads-team.

Subcommando's:
  setup              schrijft een google-ads.yaml-template; --oauth haalt een refresh token op
  check              controleert de verbinding met het account
  export             exporteert accountdata naar CSV's + samenvatting (alleen-lezen)
  apply <plan.json>  voert (na goedkeuring) de acties uit een plan uit
  rollback <log>     draait een eerdere apply-run terug
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .config import (
    CUSTOMER_ENV_VAR,
    find_config_path,
    resolve_customer_id,
    run_oauth_flow,
    run_oauth_flow_manual,
    update_yaml_values,
    write_template,
)
from .models import Plan, validate_plan


def _eprint(*args, **kwargs) -> None:
    print(*args, file=sys.stderr, **kwargs)


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _require_customer(args: argparse.Namespace) -> str:
    customer = resolve_customer_id(getattr(args, "customer", None))
    if not customer:
        _eprint(
            "Geen klant-ID opgegeven. Gebruik --customer 1234567890 "
            f"of zet de omgevingsvariabele {CUSTOMER_ENV_VAR}."
        )
        raise SystemExit(2)
    return customer


def _connect(args: argparse.Namespace):
    from .client import AdsClient, AdsError

    customer = _require_customer(args)
    try:
        return AdsClient.connect(customer, config_path=getattr(args, "config", None))
    except AdsError as exc:
        _eprint(f"Fout: {exc}")
        raise SystemExit(1)


# ======================================================================
# setup
# ======================================================================

def cmd_setup(args: argparse.Namespace) -> int:
    path = Path(args.out)
    if args.oauth:
        client_id = input("OAuth client_id: ").strip()
        client_secret = input("OAuth client_secret: ").strip()
        if not client_id or not client_secret:
            _eprint("client_id en client_secret zijn verplicht voor --oauth.")
            return 2
        try:
            if args.manual:
                token = run_oauth_flow_manual(client_id, client_secret)
            else:
                token = run_oauth_flow(client_id, client_secret)
        except RuntimeError as exc:
            _eprint(f"Fout: {exc}")
            return 1
        except Exception as exc:  # bijv. ongeldige/verlopen code geplakt
            _eprint(f"Inloggen mislukte: {exc}")
            return 1
        config = find_config_path(str(path))
        if config and update_yaml_values(
            config,
            {"client_id": client_id, "client_secret": client_secret,
             "refresh_token": token},
        ):
            print(f"\nGelukt! client_id, client_secret en refresh_token zijn "
                  f"ingevuld in {config}.")
            print("Vul daar nog de developer_token in (en login_customer_id bij een MCC).")
        else:
            print("\nGelukt! Zet deze waarde in je google-ads.yaml:\n")
            print(f'refresh_token: "{token}"')
        return 0

    if write_template(path, overwrite=args.force):
        print(f"Template geschreven naar {path}.")
    else:
        print(f"{path} bestaat al; gebruik --force om te overschrijven.")
    print("Volg docs/GOOGLE-ADS-API.md om alle waarden in te vullen.")
    print("Genereer daarna een refresh token met: google-ads-team setup --oauth")
    return 0


# ======================================================================
# check
# ======================================================================

def cmd_check(args: argparse.Namespace) -> int:
    from . import queries

    client = _connect(args)
    config = find_config_path(getattr(args, "config", None))
    print(f"Configuratie: {config or 'omgevingsvariabelen'}")
    row = client.search_one(queries.ACCOUNT)
    if row is None:
        _eprint("Verbonden, maar geen accountgegevens ontvangen.")
        return 1
    c = row.customer
    print(f"✓ Verbonden met account {c.descriptive_name!r} ({c.id})")
    print(f"  valuta {c.currency_code}, tijdzone {c.time_zone}")
    return 0


# ======================================================================
# export
# ======================================================================

def cmd_export(args: argparse.Namespace) -> int:
    from .exporter import run_export

    client = _connect(args)
    out_dir = Path(args.out_dir or f"ads-export-{client.customer_id}-{_stamp()}")
    print(f"Export van account {client.customer_id} (afgelopen {args.days} dagen) → {out_dir}/")
    counts = run_export(client, out_dir, days=args.days, quiet=args.quiet)
    total = sum(counts.values())
    print(f"\nKlaar: {total} rijen in {len(counts)} bestanden; zie {out_dir}/samenvatting.md")
    print("Analyseer met het team: /google-ads-team Beoordeel de export in "
          f"{out_dir}/")
    return 0


# ======================================================================
# apply
# ======================================================================

def cmd_apply(args: argparse.Namespace) -> int:
    from .applier import apply_plan, rollback_log_json
    from .models import normalize_customer_id

    plan_path = Path(args.plan)
    try:
        plan = Plan.from_json(plan_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        _eprint(f"Plan lezen mislukte: {exc}")
        return 2

    errors = validate_plan(plan)
    if errors:
        _eprint("Het plan is ongeldig:")
        for err in errors:
            _eprint(f"  - {err}")
        return 2

    if getattr(args, "customer", None):
        override = normalize_customer_id(args.customer)
        if override != plan.customer_id:
            _eprint(
                f"Let op: --customer ({override}) wijkt af van het plan "
                f"({plan.customer_id}); het plan-account wordt gebruikt."
            )
    args.customer = plan.customer_id
    client = _connect(args)

    print(f"Plan: {plan_path} — {len(plan.actions)} acties voor account {plan.customer_id}")
    if plan.notes:
        print(f"Notities: {plan.notes}")
    if args.dry_run:
        print("Dry-run: er wordt NIETS gewijzigd.")

    result = apply_plan(client, plan, dry_run=args.dry_run, yes_all=args.yes_all)

    print(f"\nResultaat: {result.done} uitgevoerd, {result.skipped} overgeslagen, "
          f"{result.failed} mislukt.")
    if result.entries:
        log_path = Path(f"rollback-ads-{plan.customer_id}-{_stamp()}.json")
        log_path.write_text(
            rollback_log_json(plan.customer_id, result.entries, _now_iso()),
            encoding="utf-8",
        )
        print(f"Rollback-log: {log_path}")
        print(f"Terugdraaien kan met: google-ads-team rollback {log_path}")
    return 0 if result.failed == 0 else 1


# ======================================================================
# rollback
# ======================================================================

def cmd_rollback(args: argparse.Namespace) -> int:
    from .applier import rollback

    log_path = Path(args.log)
    try:
        log_data = json.loads(log_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        _eprint(f"Rollback-log lezen mislukte: {exc}")
        return 2

    args.customer = log_data.get("customer_id", getattr(args, "customer", None))
    client = _connect(args)

    executed = log_data.get("executed", [])
    print(f"Rollback-log: {log_path} — {len(executed)} uitgevoerde acties "
          f"voor account {client.customer_id}")
    result = rollback(client, log_data, yes_all=args.yes_all)
    print(f"\nResultaat: {result.done} teruggedraaid, {result.skipped} overgeslagen, "
          f"{result.failed} mislukt.")
    return 0 if result.failed == 0 else 1


# ======================================================================
# parser
# ======================================================================

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="google-ads-team",
        description="Google Ads API-koppeling voor het virtuele Google Ads-team.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("setup", help="schrijf een google-ads.yaml-template of haal een refresh token op")
    p.add_argument("--out", default="google-ads.yaml", help="pad voor het template")
    p.add_argument("--force", action="store_true", help="overschrijf een bestaand bestand")
    p.add_argument("--oauth", action="store_true", help="doorloop de OAuth-flow voor een refresh token")
    p.add_argument("--manual", action="store_true",
                   help="OAuth zonder lokale browser: URL plakken i.p.v. automatisch openen "
                        "(voor servers/remote sessies)")
    p.set_defaults(func=cmd_setup)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--customer", help="klant-ID, bijv. 123-456-7890")
        p.add_argument("--config", help="pad naar google-ads.yaml")

    p = sub.add_parser("check", help="controleer de verbinding met het account")
    common(p)
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("export", help="exporteer accountdata naar CSV's (alleen-lezen)")
    common(p)
    p.add_argument("--days", type=int, default=30, help="aantal dagen historie (standaard 30)")
    p.add_argument("--out-dir", help="uitvoermap (standaard ads-export-<account>-<datum>)")
    p.add_argument("--quiet", action="store_true", help="geen voortgang per bestand")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("apply", help="voer (na goedkeuring) de acties uit een plan uit")
    common(p)
    p.add_argument("plan", help="pad naar het plan (JSON)")
    p.add_argument("--dry-run", action="store_true", help="toon wat er zou gebeuren, wijzig niets")
    p.add_argument("--yes-all", action="store_true", help="voer alles uit zonder per actie te vragen")
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser("rollback", help="draai een eerdere apply-run terug")
    common(p)
    p.add_argument("log", help="pad naar het rollback-log (JSON)")
    p.add_argument("--yes-all", action="store_true", help="draai alles terug zonder per actie te vragen")
    p.set_defaults(func=cmd_rollback)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except SystemExit as exc:  # nette fouten uit subcommando's → returncode
        return int(exc.code or 0)
    except KeyboardInterrupt:
        _eprint("\nAfgebroken.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
