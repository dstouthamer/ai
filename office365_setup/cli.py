"""Command-line interface voor office365-setup.

Subcommando's:
  sessie       start de interactieve hulpsessie-bot (stap voor stap, met
               gegenereerd installatiescript en een sessieverslag achteraf)
  scripts      genereert alleen Office365Setup.ps1 + configuration.xml +
               INSTRUCTIES.txt, zonder wizard
  checklist    print het volledige stappenplan (om te lezen of printen)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .models import (
    KANALEN,
    Licentie,
    SetupConfig,
    UITSLUITBARE_APPS,
    valideer_taal,
)


def _eprint(*a, **k):
    print(*a, file=sys.stderr, **k)


def _config_uit_args(args: argparse.Namespace) -> SetupConfig:
    uitgesloten = list(dict.fromkeys(args.zonder)) if args.zonder else None
    config = SetupConfig(
        klantnaam=args.klant or "",
        licentie=Licentie(args.licentie) if args.licentie else Licentie.FAMILIE,
        taal=valideer_taal(args.taal),
        editie="32" if args.bits_32 else "64",
        kanaal=KANALEN[args.kanaal],
        verwijder_oude_office=not args.behoud_oude_office,
    )
    if uitgesloten is not None:
        config.uitgesloten_apps = uitgesloten
    return config


def _vraag_licentie() -> Licentie:
    print("Welke Microsoft 365-licentie heeft de klant?")
    opties = list(Licentie)
    for i, lic in enumerate(opties, 1):
        print(f"  {i}. {lic.label}")
    while True:
        keuze = input(f"→ nummer [1-{len(opties)}]: ").strip()
        if keuze.isdigit() and 1 <= int(keuze) <= len(opties):
            return opties[int(keuze) - 1]
        print("  Ongeldige keuze, probeer opnieuw.")


# ======================================================================
# sessie
# ======================================================================

def cmd_sessie(args: argparse.Namespace) -> int:
    from .report import schrijf_verslag
    from .scripts import schrijf_scripts
    from .wizard import Wizard

    if not args.klant:
        args.klant = input("Naam van de klant (voor het verslag): ").strip()
    if not args.licentie:
        args.licentie = _vraag_licentie().value
    config = _config_uit_args(args)

    out_dir = Path(args.out_dir)
    bestanden: list[Path] = []
    script_pad = "Office365Setup.ps1"
    if config.licentie.heeft_desktop_apps:
        bestanden = schrijf_scripts(config, out_dir)
        script_pad = str(bestanden[0])
        print(f"\n✓ Installatiescript en instructies klaargezet in {out_dir}/")
    else:
        print(f"\nℹ {config.licentie.label}: geen desktop-apps, dus geen "
              "installatiescript — de wizard volgt de web-route.")

    wizard = Wizard(config, script_pad=script_pad)
    sessie = wizard.run()

    verslag_pad = schrijf_verslag(config, sessie, out_dir, bestanden)
    print(f"✓ Sessieverslag: {verslag_pad}")
    return 1 if sessie.afgebroken else 0


# ======================================================================
# scripts
# ======================================================================

def cmd_scripts(args: argparse.Namespace) -> int:
    from .scripts import GeenDesktopAppsError, schrijf_scripts

    if not args.licentie:
        _eprint("✗ Kies een licentie met --licentie (bv. --licentie familie).")
        return 2
    config = _config_uit_args(args)
    try:
        bestanden = schrijf_scripts(config, Path(args.out_dir))
    except GeenDesktopAppsError as e:
        _eprint(f"✗ {e}")
        return 2
    for pad in bestanden:
        print(f"✓ {pad}")
    print("\nStuur alleen Office365Setup.ps1 naar de klant-pc "
          "(via AnyDesk → bestandsoverdracht); zie INSTRUCTIES.txt.")
    return 0


# ======================================================================
# checklist
# ======================================================================

def cmd_checklist(args: argparse.Namespace) -> int:
    from .wizard import bouw_stappen

    config = _config_uit_args(args)
    stappen = bouw_stappen(config)
    print(f"Stappenplan hulpsessie Microsoft 365 — {config.licentie.label}\n")
    for nummer, stap in enumerate(stappen, 1):
        extra = " (optioneel)" if stap.optioneel else ""
        print(f"{nummer}. {stap.titel}{extra}")
        print(f"   Doel: {stap.doel}")
        for actie in stap.acties:
            print(f"   - {actie}")
        for tip in stap.tips:
            print(f"   💡 {tip}")
        print()
    return 0


# ======================================================================
# parser
# ======================================================================

def _voeg_config_opties_toe(p: argparse.ArgumentParser) -> None:
    p.add_argument("--klant", help="naam van de klant (voor verslag en script)")
    p.add_argument(
        "--licentie",
        choices=[lic.value for lic in Licentie],
        help="Microsoft 365-licentie van de klant",
    )
    p.add_argument("--taal", default="nl-nl",
                   help="taal van Office (standaard nl-nl; ook bv. en-us of MatchOS)")
    p.add_argument("--32-bits", dest="bits_32", action="store_true",
                   help="installeer 32-bits in plaats van 64-bits")
    p.add_argument("--kanaal", choices=sorted(KANALEN), default="current",
                   help="update-kanaal (standaard current)")
    p.add_argument("--zonder", action="append", choices=UITSLUITBARE_APPS,
                   metavar="APP",
                   help="app uitsluiten van installatie (herhaalbaar); "
                        f"standaard: Groove en Lync. Keuze uit: {', '.join(UITSLUITBARE_APPS)}")
    p.add_argument("--behoud-oude-office", action="store_true",
                   help="oude MSI-Office NIET automatisch laten verwijderen")
    p.add_argument("--out-dir", default="office365-sessie",
                   help="map voor scripts en verslag (standaard office365-sessie)")


def maak_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="office365-setup",
        description="Hulpsessie-bot: begeleidt het downloaden, installeren en "
                    "instellen van Microsoft 365 bij een klant via AnyDesk. "
                    "Vraagt nooit om wachtwoorden van de klant.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_sessie = sub.add_parser("sessie", help="start de interactieve hulpsessie")
    _voeg_config_opties_toe(p_sessie)
    p_sessie.set_defaults(func=cmd_sessie)

    p_scripts = sub.add_parser("scripts", help="genereer alleen de bestanden voor de klant-pc")
    _voeg_config_opties_toe(p_scripts)
    p_scripts.set_defaults(func=cmd_scripts)

    p_check = sub.add_parser("checklist", help="print het volledige stappenplan")
    _voeg_config_opties_toe(p_check)
    p_check.set_defaults(func=cmd_checklist)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = maak_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ValueError as e:
        _eprint(f"✗ {e}")
        return 2
    except KeyboardInterrupt:
        _eprint("\nAfgebroken.")
        return 130
    except BrokenPipeError:
        # uitvoer ging naar bv. `| head`; geen fout
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
