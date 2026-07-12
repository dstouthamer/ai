"""Sessieverslag in Markdown: wat is er gedaan, wat is overgeslagen, notities.

Het verslag bevat bewust géén inloggegevens — die zijn er ook nooit geweest.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from .models import SessieResultaat, SetupConfig, StapStatus


def maak_verslag(
    config: SetupConfig,
    sessie: SessieResultaat,
    bestanden: Optional[list[Path]] = None,
    nu: Optional[datetime] = None,
) -> str:
    nu = nu or datetime.now()
    regels: list[str] = []
    w = regels.append

    w(f"# Sessieverslag Microsoft 365 — {config.klantnaam or 'klant'}")
    w("")
    w(f"- **Datum:** {nu.strftime('%d-%m-%Y %H:%M')}")
    w(f"- **Licentie:** {config.licentie.label}")
    if config.licentie.heeft_desktop_apps:
        w(f"- **Installatie:** {config.editie}-bits, taal {config.taal}, "
          f"kanaal {config.kanaal}")
        if config.uitgesloten_apps:
            w(f"- **Niet geïnstalleerd:** {', '.join(config.uitgesloten_apps)}")
        if config.verwijder_oude_office:
            w("- **Oude MSI-Office:** wordt tijdens installatie verwijderd (RemoveMSI)")
    else:
        w("- **Installatie:** geen (licentie bevat alleen web-apps)")
    if sessie.afgebroken:
        w("- **Status:** ⚠️ sessie voortijdig gestopt")
    w("")

    w("## Stappen")
    w("")
    w("| # | Stap | Status |")
    w("|---|------|--------|")
    for i, res in enumerate(sessie.resultaten, 1):
        w(f"| {i} | {res.stap.titel} | {res.status.symbool} {res.status.value} |")
    w("")

    met_notities = [r for r in sessie.resultaten if r.notities]
    if met_notities:
        w("## Notities")
        w("")
        for res in met_notities:
            w(f"**{res.stap.titel}**")
            for notitie in res.notities:
                w(f"- {notitie}")
            w("")

    if bestanden:
        w("## Gegenereerde bestanden")
        w("")
        for pad in bestanden:
            w(f"- `{pad}`")
        w("")

    w("## Nazorg-checklist")
    w("")
    w("- [ ] Werkmap `%TEMP%\\Office365Setup` op de klant-pc opgeruimd")
    w("- [ ] Onbeheerde toegang / vaste wachtwoorden in AnyDesk verwijderd")
    w("- [ ] Klant weet hoe Word" +
      (" en Outlook" if config.licentie.heeft_desktop_apps else " (op office.com)") +
      " te openen zijn")
    w("- [ ] AnyDesk-verbinding zichtbaar voor de klant verbroken")
    w("")
    return "\n".join(regels)


def schrijf_verslag(
    config: SetupConfig,
    sessie: SessieResultaat,
    out_dir: Path,
    bestanden: Optional[list[Path]] = None,
    nu: Optional[datetime] = None,
) -> Path:
    nu = nu or datetime.now()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    naam_deel = (config.klantnaam or "klant").strip().lower().replace(" ", "-")
    pad = out_dir / f"sessieverslag-{naam_deel}-{nu.strftime('%Y%m%d-%H%M')}.md"
    pad.write_text(maak_verslag(config, sessie, bestanden, nu=nu), encoding="utf-8")
    return pad
