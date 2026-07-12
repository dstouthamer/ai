"""Kern-datamodellen voor office365-setup.

Gebruikersgerichte tekst is Nederlands; identifiers en code-commentaar zijn
Engels waar dat natuurlijker leest (zelfde conventie als wp_seo_audit).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class Licentie(str, Enum):
    """Microsoft 365-abonnementen die in de praktijk het meest voorkomen.

    Het ODT-product-ID bepaalt welke desktopversie de Office Deployment Tool
    installeert. Business Basic heeft géén desktop-apps: die klant werkt in de
    webversies op office.com (de wizard schakelt dan naar de web-route).
    """

    FAMILIE = "familie"
    PERSONAL = "personal"
    BUSINESS_BASIC = "business-basic"
    BUSINESS_STANDARD = "business-standard"
    BUSINESS_PREMIUM = "business-premium"
    APPS_BUSINESS = "apps-business"
    APPS_ENTERPRISE = "apps-enterprise"

    @property
    def label(self) -> str:
        return {
            Licentie.FAMILIE: "Microsoft 365 Family (Gezin)",
            Licentie.PERSONAL: "Microsoft 365 Personal",
            Licentie.BUSINESS_BASIC: "Microsoft 365 Business Basic (alleen web-apps)",
            Licentie.BUSINESS_STANDARD: "Microsoft 365 Business Standard",
            Licentie.BUSINESS_PREMIUM: "Microsoft 365 Business Premium",
            Licentie.APPS_BUSINESS: "Microsoft 365-apps voor bedrijven",
            Licentie.APPS_ENTERPRISE: "Microsoft 365-apps voor ondernemingen (E3/E5)",
        }[self]

    @property
    def product_id(self) -> Optional[str]:
        """ODT-product-ID, of None als de licentie geen desktop-apps bevat."""
        return {
            Licentie.FAMILIE: "O365HomePremRetail",
            Licentie.PERSONAL: "O365HomePremRetail",
            Licentie.BUSINESS_BASIC: None,
            Licentie.BUSINESS_STANDARD: "O365BusinessRetail",
            Licentie.BUSINESS_PREMIUM: "O365BusinessRetail",
            Licentie.APPS_BUSINESS: "O365BusinessRetail",
            Licentie.APPS_ENTERPRISE: "O365ProPlusRetail",
        }[self]

    @property
    def heeft_desktop_apps(self) -> bool:
        return self.product_id is not None

    @property
    def werk_of_school(self) -> bool:
        """True als de klant inlogt met een werk- of schoolaccount."""
        return self not in (Licentie.FAMILIE, Licentie.PERSONAL)


# Update-kanalen van Click-to-Run (CLI-waarde -> ODT-waarde).
KANALEN = {
    "current": "Current",
    "monthly-enterprise": "MonthlyEnterprise",
    "semi-annual": "SemiAnnual",
}

# Apps die via <ExcludeApp> uit de installatie gelaten kunnen worden.
UITSLUITBARE_APPS = (
    "Access",
    "Bing",
    "Excel",
    "Groove",
    "Lync",
    "OneDrive",
    "OneNote",
    "Outlook",
    "PowerPoint",
    "Publisher",
    "Teams",
    "Word",
)

# Groove (oude OneDrive voor Bedrijven-client) en Lync (Skype voor Bedrijven)
# zijn verouderd en verwarren klanten alleen maar; standaard uitsluiten.
STANDAARD_UITGESLOTEN = ("Groove", "Lync")

_TAAL_RE = re.compile(r"^[a-z]{2,3}-[a-z]{2,4}$", re.IGNORECASE)


def valideer_taal(taal: str) -> str:
    """Normaliseert en valideert een ODT-taalcode (bv. nl-nl) of MatchOS."""
    taal = taal.strip()
    if taal.lower() == "matchos":
        return "MatchOS"
    if not _TAAL_RE.match(taal):
        raise ValueError(
            f"Ongeldige taalcode {taal!r}: gebruik bv. nl-nl, en-us of MatchOS."
        )
    return taal.lower()


@dataclass
class SetupConfig:
    """Alle keuzes voor één hulpsessie / één gegenereerd installatiescript."""

    klantnaam: str = ""
    licentie: Licentie = Licentie.FAMILIE
    taal: str = "nl-nl"
    editie: str = "64"  # "64" of "32"
    kanaal: str = "Current"
    uitgesloten_apps: list[str] = field(
        default_factory=lambda: list(STANDAARD_UITGESLOTEN)
    )
    # <RemoveMSI/>: laat de installatie oude MSI-versies (Office 2016 en
    # ouder) netjes verwijderen. Door Microsoft aanbevolen; uitschakelbaar.
    verwijder_oude_office: bool = True


class StapStatus(str, Enum):
    KLAAR = "klaar"
    OVERGESLAGEN = "overgeslagen"
    NIET_UITGEVOERD = "niet uitgevoerd"

    @property
    def symbool(self) -> str:
        return {
            StapStatus.KLAAR: "✓",
            StapStatus.OVERGESLAGEN: "→",
            StapStatus.NIET_UITGEVOERD: "·",
        }[self]


@dataclass
class Stap:
    """Eén stap in de hulpsessie: wat je doet, en tips als het tegenzit."""

    key: str
    titel: str
    doel: str
    acties: list[str]
    tips: list[str] = field(default_factory=list)
    kritiek: bool = False  # bij overslaan/stoppen eindigt de sessie
    optioneel: bool = False


@dataclass
class StapResultaat:
    stap: Stap
    status: StapStatus
    notities: list[str] = field(default_factory=list)


@dataclass
class SessieResultaat:
    resultaten: list[StapResultaat]
    afgebroken: bool = False
