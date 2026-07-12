"""Genereert de bestanden voor op de klant-pc.

Drie bestanden, allemaal zonder gevoelige gegevens:

- ``Office365Setup.ps1``   — zelfstandig PowerShell-script dat het systeem
  controleert, de officiële Office Deployment Tool van Microsofts CDN
  downloadt en de installatie met zichtbare voortgang start. Het script
  vraagt nooit om wachtwoorden; inloggen doet de klant zelf in de officiële
  Microsoft-vensters.
- ``configuration.xml``    — dezelfde ODT-configuratie als los bestand,
  ter referentie (het .ps1 heeft hem al ingebed; alleen het .ps1 hoeft
  naar de klant-pc).
- ``INSTRUCTIES.txt``      — spiekbriefje voor de helper.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional
from xml.sax.saxutils import quoteattr

from .models import SetupConfig

# Officiële, door Microsoft onderhouden download van de Office Deployment
# Tool (het Click-to-Run-setupprogramma). Geen mirrors, geen derden.
ODT_URL = "https://officecdn.microsoft.com/pr/wsus/setup.exe"

MIN_VRIJE_GB = 10
MIN_WINDOWS_BUILD = 17763  # Windows 10 versie 1809, minimum voor Microsoft 365


class GeenDesktopAppsError(ValueError):
    """De gekozen licentie bevat geen desktop-apps (bv. Business Basic)."""

    def __init__(self, config: SetupConfig):
        super().__init__(
            f"{config.licentie.label} bevat geen desktop-apps; er valt niets "
            "te installeren. Gebruik de web-apps op https://www.office.com "
            "of upgrade de licentie (bv. naar Business Standard)."
        )


def configuration_xml(config: SetupConfig) -> str:
    """De ODT-configuratie (configuration.xml) voor deze sessie."""
    product_id = config.licentie.product_id
    if product_id is None:
        raise GeenDesktopAppsError(config)

    regels = [
        "<Configuration>",
        f"  <Add OfficeClientEdition={quoteattr(config.editie)} "
        f"Channel={quoteattr(config.kanaal)}>",
        f"    <Product ID={quoteattr(product_id)}>",
        f"      <Language ID={quoteattr(config.taal)} />",
    ]
    for app in config.uitgesloten_apps:
        regels.append(f"      <ExcludeApp ID={quoteattr(app)} />")
    regels += [
        "    </Product>",
        "  </Add>",
        '  <Updates Enabled="TRUE" />',
    ]
    if config.verwijder_oude_office:
        regels.append("  <RemoveMSI />")
    # Display Full: de klant ziet de voortgang op het eigen scherm.
    regels += [
        '  <Display Level="Full" AcceptEULA="TRUE" />',
        "</Configuration>",
    ]
    return "\n".join(regels) + "\n"


def setup_ps1(config: SetupConfig, nu: Optional[datetime] = None) -> str:
    """Het zelfstandige installatiescript voor op de pc van de klant."""
    xml = configuration_xml(config)  # valideert ook de licentie
    nu = nu or datetime.now()
    datum = nu.strftime("%d-%m-%Y")
    klant = config.klantnaam or "de klant"
    account_soort = (
        "het werk- of schoolaccount"
        if config.licentie.werk_of_school
        else "het persoonlijke Microsoft-account"
    )

    return f'''<#
Office365Setup.ps1 - begeleide installatie van Microsoft 365 (Office)
Gegenereerd op {datum} voor {klant} ({config.licentie.label}).

Gebruik, op de pc van de klant tijdens de AnyDesk-sessie:
  1. Open PowerShell als administrator (Start -> typ "powershell" ->
     rechtermuisknop -> Als administrator uitvoeren).
  2. Ga naar de map met dit bestand, bv.:  cd $env:USERPROFILE\\Downloads
  3. Start:  powershell -ExecutionPolicy Bypass -File .\\Office365Setup.ps1

Dit script vraagt NOOIT om wachtwoorden. Aanmelden bij Microsoft doet de
klant altijd zelf, in de officiële vensters van Office of office.com.
#>

$ErrorActionPreference = "Stop"

function Vraag-Doorgaan([string]$Vraag) {{
    $antwoord = Read-Host "$Vraag [j/n]"
    if ($antwoord -notin @("j", "J", "ja", "Ja", "JA")) {{
        Write-Host "Gestopt. Er is niets gewijzigd." -ForegroundColor Yellow
        Stop-Transcript | Out-Null
        exit 1
    }}
}}

# --- 0. Administrator-controle -------------------------------------------
$identiteit = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $identiteit.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {{
    Write-Host "Dit script moet als administrator draaien." -ForegroundColor Red
    Write-Host "Sluit dit venster, open PowerShell opnieuw via rechtermuisknop ->"
    Write-Host "'Als administrator uitvoeren' en start het script nog eens."
    Read-Host "Druk op Enter om af te sluiten"
    exit 1
}}

$werkmap = Join-Path $env:TEMP "Office365Setup"
New-Item -ItemType Directory -Force -Path $werkmap | Out-Null
Start-Transcript -Path (Join-Path $werkmap "installatie-logboek.txt") -Append | Out-Null

Write-Host ""
Write-Host "=== Microsoft 365 installeren ({config.licentie.label}) ===" -ForegroundColor Cyan
Write-Host "Werkmap en logboek: $werkmap"
Write-Host ""

# --- 1. Systeemcontrole ---------------------------------------------------
$os = Get-CimInstance Win32_OperatingSystem
Write-Host ("Windows : {{0}} (build {{1}})" -f $os.Caption, $os.BuildNumber)
if ([int]$os.BuildNumber -lt {MIN_WINDOWS_BUILD}) {{
    Write-Host "Deze Windows-versie is te oud voor Microsoft 365 (minimaal Windows 10 versie 1809)." -ForegroundColor Red
    Write-Host "Werk Windows eerst bij via Instellingen -> Windows Update."
    Vraag-Doorgaan "Toch doorgaan (afgeraden)?"
}}

$schijf = Get-PSDrive -Name C
$vrijGb = [math]::Round($schijf.Free / 1GB, 1)
Write-Host ("Schijf C: {{0}} GB vrij" -f $vrijGb)
if ($vrijGb -lt {MIN_VRIJE_GB}) {{
    Write-Host "Minder dan {MIN_VRIJE_GB} GB vrij; de installatie kan mislukken." -ForegroundColor Yellow
    Write-Host "Ruim eerst op (Instellingen -> Systeem -> Opslag) of ga bewust door."
    Vraag-Doorgaan "Toch doorgaan?"
}}

# --- 2. Bestaande Office-installaties --------------------------------------
$c2r = Get-ItemProperty "HKLM:\\SOFTWARE\\Microsoft\\Office\\ClickToRun\\Configuration" -ErrorAction SilentlyContinue
if ($c2r) {{
    Write-Host ""
    Write-Host "Let op: er staat al een Office-installatie op deze pc:" -ForegroundColor Yellow
    Write-Host ("  Versie   : {{0}}" -f $c2r.VersionToReport)
    Write-Host ("  Producten: {{0}}" -f $c2r.ProductReleaseIds)
    Write-Host "Doorgaan voegt de gekozen editie toe of wijzigt de bestaande installatie."
    Vraag-Doorgaan "Doorgaan?"
}}
{_removemsi_melding(config)}
# --- 3. Office Deployment Tool downloaden (officiële Microsoft-bron) ------
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$odt = Join-Path $werkmap "setup.exe"
Write-Host ""
Write-Host "Downloaden van {ODT_URL} ..."
Invoke-WebRequest -Uri "{ODT_URL}" -OutFile $odt
Write-Host "Download gereed."

# --- 4. Configuratie wegschrijven ------------------------------------------
$configXml = @'
{xml.rstrip()}
'@
$configPad = Join-Path $werkmap "configuration.xml"
Set-Content -Path $configPad -Value $configXml -Encoding UTF8

# --- 5. Installatie starten -------------------------------------------------
Write-Host ""
Write-Host "De installatie van Microsoft 365 wordt nu gestart." -ForegroundColor Cyan
Write-Host "Er verschijnt een Office-venster met zichtbare voortgang; dit kan"
Write-Host "afhankelijk van de internetsnelheid 10 tot 30 minuten duren."
$proces = Start-Process -FilePath $odt -ArgumentList "/configure", "`"$configPad`"" -Wait -PassThru
if ($proces.ExitCode -ne 0) {{
    Write-Host ""
    Write-Host ("De installatie is niet goed afgerond (code {{0}})." -f $proces.ExitCode) -ForegroundColor Red
    Write-Host "Meest voorkomende oplossingen:"
    Write-Host "  - Controleer de internetverbinding en start het script opnieuw."
    Write-Host "  - Herstart de pc (een eerdere update kan in de weg zitten) en probeer opnieuw."
    Write-Host "  - Zet antivirus van derden tijdelijk uit en daarna WEER AAN."
    Write-Host "  - Controleer de vrije schijfruimte (minimaal {MIN_VRIJE_GB} GB)."
    Write-Host "Het volledige logboek staat in: $werkmap"
    Stop-Transcript | Out-Null
    exit $proces.ExitCode
}}

# --- 6. Activeren (door de klant zelf) --------------------------------------
Write-Host ""
Write-Host "Installatie gelukt!" -ForegroundColor Green
Write-Host ""
Write-Host "Laatste stap - activeren:"
Write-Host "  1. Open Word (Start -> typ 'Word')."
Write-Host "  2. Laat de KLANT ZELF aanmelden met {account_soort}."
Write-Host "     (Vraag nooit het wachtwoord; kijk weg terwijl het wordt getypt.)"
Write-Host "  3. Controleer via Bestand -> Account dat er 'Product geactiveerd' staat."
Write-Host ""
Write-Host "Klaar. Dit venster mag dicht; het logboek staat in $werkmap."
Stop-Transcript | Out-Null
'''


def _removemsi_melding(config: SetupConfig) -> str:
    if not config.verwijder_oude_office:
        return ""
    return """
$msiOffice = Get-ItemProperty "HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*" -ErrorAction SilentlyContinue |
    Where-Object { $_.DisplayName -match "Microsoft Office" -and $_.WindowsInstaller -eq 1 }
if ($msiOffice) {
    Write-Host ""
    Write-Host "Gevonden oude Office-versie(s) die tijdens de installatie worden verwijderd:" -ForegroundColor Yellow
    $msiOffice | ForEach-Object { Write-Host ("  - " + $_.DisplayName) }
    Vraag-Doorgaan "Akkoord met verwijderen van deze oude versie(s)?"
}
"""


def instructies_txt(config: SetupConfig) -> str:
    """Spiekbriefje voor de helper, naast het gegenereerde script."""
    web = "" if config.licentie.heeft_desktop_apps else (
        "LET OP: deze licentie heeft geen desktop-apps. Gebruik de web-apps\n"
        "op https://www.office.com of upgrade de licentie.\n\n"
    )
    return f"""INSTRUCTIES — Microsoft 365 installeren bij {config.klantnaam or 'de klant'}
Licentie: {config.licentie.label}

{web}1. Stuur ALLEEN Office365Setup.ps1 naar de pc van de klant, via
   AnyDesk -> bestandsoverdracht (of laat de klant hem zelf ophalen).
   configuration.xml is alleen ter referentie; die zit al in het script.

2. Open op de klant-pc PowerShell als administrator en start:
     powershell -ExecutionPolicy Bypass -File .\\Office365Setup.ps1

3. Het script controleert Windows-versie, schijfruimte en bestaande
   Office-installaties, downloadt de installatie rechtstreeks bij
   Microsoft ({ODT_URL})
   en toont de voortgang op het scherm van de klant.

4. Aanmelden/activeren doet de klant ZELF (Word openen -> aanmelden).
   Vraag nooit om wachtwoorden en kijk weg terwijl ze getypt worden.

5. Ruim na afloop op: de werkmap %TEMP%\\Office365Setup mag weg
   (bewaar eerst het logboek als je dat wilt) en verwijder in AnyDesk
   eventuele onbeheerde toegang die tijdens de sessie is ingesteld.
"""


def schrijf_scripts(
    config: SetupConfig, out_dir: Path, nu: Optional[datetime] = None
) -> list[Path]:
    """Schrijft de drie bestanden en geeft de paden terug."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    ps1 = out_dir / "Office365Setup.ps1"
    xml = out_dir / "configuration.xml"
    txt = out_dir / "INSTRUCTIES.txt"

    # utf-8-sig (BOM): Windows PowerShell 5.1 leest het bestand anders als
    # ANSI en toont accenten (é, ë) verminkt.
    ps1.write_text(setup_ps1(config, nu=nu), encoding="utf-8-sig")
    xml.write_text(configuration_xml(config), encoding="utf-8")
    txt.write_text(instructies_txt(config), encoding="utf-8")
    return [ps1, xml, txt]
