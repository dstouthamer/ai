"""De sessie-bot: leidt de helper stap voor stap door een AnyDesk-hulpsessie
waarin Microsoft 365 wordt gedownload, geïnstalleerd en ingesteld.

Twee vaste principes zitten in elke sessie ingebakken:

1. **Toestemming en transparantie.** De sessie begint pas na expliciete
   toestemming van de klant, de klant kijkt de hele sessie mee en kan op
   elk moment de verbinding verbreken.
2. **Nooit wachtwoorden.** De helper vraagt nooit naar wachtwoorden of
   verificatiecodes; de klant typt die altijd zelf in de officiële
   Microsoft-vensters. Ook deze tool slaat nergens inloggegevens op.
"""
from __future__ import annotations

from typing import Callable, Optional

from .models import (
    Licentie,
    SessieResultaat,
    SetupConfig,
    Stap,
    StapResultaat,
    StapStatus,
)

InvoerFn = Callable[[str], str]
UitvoerFn = Callable[[str], None]


def bouw_stappen(config: SetupConfig, script_pad: str = "Office365Setup.ps1") -> list[Stap]:
    """Stelt het stappenplan samen op basis van de licentie van de klant."""
    account_soort = (
        "een werk- of schoolaccount"
        if config.licentie.werk_of_school
        else "een persoonlijk Microsoft-account"
    )

    stappen: list[Stap] = [
        Stap(
            key="toestemming",
            titel="Toestemming en afspraken",
            doel="De klant weet wat er gaat gebeuren en heeft er expliciet mee ingestemd.",
            kritiek=True,
            acties=[
                "Leg uit wat je gaat doen: Microsoft 365 downloaden, installeren en instellen.",
                "Vraag expliciete toestemming om (tijdelijk) het scherm over te nemen.",
                "Spreek af dat de klant de hele sessie meekijkt en zelf alle wachtwoorden typt.",
                "Vertel dat de klant de verbinding op elk moment kan verbreken door AnyDesk te sluiten.",
            ],
            tips=[
                "Gebruik nooit de privacymodus van AnyDesk (zwart scherm bij de klant): "
                "de klant moet altijd kunnen zien wat er gebeurt.",
                "Vraag nooit om wachtwoorden of sms/authenticator-codes, ook niet 'voor het "
                "gemak'. Dat beschermt de klant én jou.",
            ],
        ),
        Stap(
            key="anydesk",
            titel="Verbinding maken via AnyDesk",
            doel="Een werkende, door de klant geaccepteerde schermverbinding.",
            acties=[
                "Laat de klant AnyDesk downloaden van de officiële site: https://anydesk.com/nl "
                "— nergens anders vandaan.",
                "Laat de klant AnyDesk starten en het rode adres (9 of 10 cijfers) voorlezen.",
                "Verbind vanaf jouw AnyDesk met dat adres; de klant klikt zelf op 'Accepteren'.",
                "Controleer samen dat je het juiste scherm ziet en dat muis en toetsenbord werken.",
            ],
            tips=[
                "Laat de klant het adres anydesk.com zelf intypen in de adresbalk; niet via "
                "advertenties in zoekresultaten klikken (daar zitten nepversies tussen).",
                "Stel geen onbeheerde toegang ('unattended access') in, tenzij dat vooraf en "
                "expliciet met de klant is afgesproken.",
            ],
        ),
        Stap(
            key="inventarisatie",
            titel="Systeem en licentie controleren",
            doel="Zeker weten dat de pc geschikt is en welke licentie de klant heeft.",
            acties=[
                "Controleer de Windows-versie: Start → typ 'winver' → Enter "
                "(minimaal Windows 10 versie 1809; Windows 11 is prima).",
                "Controleer de vrije schijfruimte op C: (minimaal 10 GB): "
                "Verkenner → Deze pc.",
                f"Bevestig de licentie van de klant: {config.licentie.label}.",
                "Kijk of er al een oude Office-versie op de pc staat: "
                "Instellingen → Apps → zoek op 'Office'.",
            ],
            tips=[
                "Windows 8.1 of ouder wordt niet ondersteund door Microsoft 365; adviseer "
                "dan eerst een Windows-upgrade of een andere oplossing.",
                "Twijfel over de licentie? Persoonlijk: laat de klant kijken op "
                "https://account.microsoft.com/services. Zakelijk: vraag het de beheerder.",
            ],
        ),
        Stap(
            key="account",
            titel="Microsoft-account en inloggen",
            doel=f"De klant is zelf ingelogd op office.com met {account_soort}.",
            acties=[
                "Open https://www.office.com en klik op 'Aanmelden'.",
                "De klant typt ZELF het e-mailadres en wachtwoord. Kijk weg terwijl het "
                "wachtwoord wordt getypt en zeg dat er ook bij — dat schept vertrouwen.",
                "Tweestapsverificatie? De klant handelt die zelf af op de eigen telefoon.",
                "Controleer rechtsboven (initialen/foto) dat het juiste account actief is.",
            ],
            tips=[
                "Wachtwoord vergeten (persoonlijk account): https://account.live.com/password/reset "
                "— de klant doorloopt dit zelf. Zakelijk: de beheerder kan het wachtwoord resetten.",
                "Kies bij de vraag 'Werk- of schoolaccount' vs 'Persoonlijk account' het type dat "
                "bij de licentie hoort; dit is de meest gemaakte inlogfout.",
                "Nog geen account? Maak er samen een aan via https://account.microsoft.com en "
                "koppel daarna de aankoop/productcode via https://microsoft365.com/setup.",
            ],
        ),
    ]

    if config.licentie.heeft_desktop_apps:
        stappen += [
            Stap(
                key="installatie",
                titel="Downloaden en installeren",
                doel="Microsoft 365 staat op de pc van de klant.",
                acties=[
                    f"Stuur {script_pad} naar de pc van de klant via AnyDesk → "
                    "bestandsoverdracht.",
                    "Open op de klant-pc PowerShell als administrator (Start → typ "
                    "'powershell' → rechtermuisknop → Als administrator uitvoeren).",
                    "Start:  powershell -ExecutionPolicy Bypass -File .\\Office365Setup.ps1",
                    "Het script controleert het systeem, downloadt de installatie rechtstreeks "
                    "bij Microsoft en toont de voortgang op het scherm van de klant.",
                ],
                tips=[
                    "Liever zonder script? Dat kan ook: op office.com (ingelogd) → "
                    "'Apps installeren' → 'Microsoft 365-apps' — de klant klikt zelf.",
                    "Foutcode 30015/30088 of blijft hangen: controleer internet, herstart de "
                    "pc, zet antivirus van derden tijdelijk uit (en daarna weer aan) en "
                    "probeer opnieuw.",
                    "De installatie duurt 10–30 minuten; gebruik die tijd voor uitleg aan de klant.",
                ],
            ),
            Stap(
                key="activatie",
                titel="Activeren",
                doel="Office is gekoppeld aan het account van de klant en volledig actief.",
                acties=[
                    "Open Word (Start → typ 'Word').",
                    f"De klant meldt zich ZELF aan met {account_soort} — hetzelfde account "
                    "als bij de stap 'Microsoft-account en inloggen'.",
                    "Controleer via Bestand → Account dat er 'Product geactiveerd' staat.",
                ],
                tips=[
                    "'Niet-gelicentieerd product'? Meld af (Bestand → Account → Afmelden), "
                    "meld opnieuw aan en controleer op account.microsoft.com/services of het "
                    "abonnement actief is.",
                    "Eén abonnement mag op 5 apparaten tegelijk actief zijn; op "
                    "account.microsoft.com kan de klant oude apparaten afmelden.",
                ],
            ),
        ]
    else:
        stappen.append(
            Stap(
                key="webapps",
                titel="Web-apps instellen (geen desktop-apps in deze licentie)",
                doel="De klant kan Word/Excel/Outlook in de browser gebruiken.",
                acties=[
                    f"Leg uit dat {config.licentie.label} geen desktop-apps bevat: "
                    "de klant werkt in de browser op https://www.office.com.",
                    "Zet office.com als favoriet en/of maak er een 'app' van: in Edge → "
                    "menu (…) → Apps → 'Deze site als een app installeren'.",
                    "Laat zien hoe de klant Word, Excel en Outlook opent vanaf office.com.",
                ],
                tips=[
                    "Wil de klant tóch desktop-apps? Dan is een upgrade nodig (bv. naar "
                    "Business Standard) via de beheerder of het Microsoft 365-beheercentrum.",
                ],
            )
        )

    if config.licentie.heeft_desktop_apps:
        outlook_open = "Open Outlook; bij de eerste start verschijnt 'Account toevoegen'."
        onedrive_acties = [
            "Klik op het wolkje rechtsonder in de taakbalk; de klant meldt zich zelf aan.",
            "Bespreek mappenback-up (Bureaublad/Documenten/Afbeeldingen): alleen "
            "aanzetten als de klant dat écht wil, en leg uit wat het doet.",
            "Laat zien hoe je aan het wolkje/vinkje ziet of een bestand gesynchroniseerd is.",
        ]
    else:
        outlook_open = ("Open Outlook op het web: https://outlook.office.com "
                        "(of via office.com → Outlook).")
        onedrive_acties = [
            "Open OneDrive via office.com → OneDrive; de klant meldt zich zelf aan.",
            "Laat zien hoe je bestanden uploadt en terugvindt in OneDrive op het web.",
        ]

    stappen += [
        Stap(
            key="outlook",
            titel="Outlook: e-mail instellen",
            doel="De mail van de klant komt binnen in Outlook.",
            optioneel=True,
            acties=[
                outlook_open,
                "De klant typt zelf het e-mailadres en daarna zelf het wachtwoord.",
                "Wacht tot de mail synchroniseert en stuur samen een testmail.",
            ],
            tips=[
                "Mail van een andere provider (Ziggo, KPN, Gmail …)? Zoek de "
                "IMAP-instellingen op de site van de provider. Voor Gmail moet IMAP aan "
                "staan en is soms een app-wachtwoord nodig — dat maakt de klant zelf aan.",
            ],
        ),
        Stap(
            key="onedrive",
            titel="OneDrive: bestanden en back-up",
            doel="De klant weet waar bestanden staan en of er een back-up loopt.",
            optioneel=True,
            acties=onedrive_acties,
            tips=[
                "Opslag: 1 TB per persoon bij Microsoft 365; slechts 5 GB bij een gratis "
                "account. Check dit vóór je een grote back-up aanzet.",
            ],
        ),
        Stap(
            key="afronding",
            titel="Afronden en opruimen",
            doel="Een tevreden klant, een schone pc en een nette afsluiting van de sessie.",
            acties=[
                "Loop samen na of alles werkt: open Word en (indien ingesteld) Outlook.",
                "Ruim op: de werkmap %TEMP%\\Office365Setup mag weg (bewaar eerst het "
                "logboek als je dat wilt), net als het gedownloade script.",
                "Verwijder in AnyDesk eventuele onbeheerde toegang of vaste wachtwoorden "
                "die tijdens de sessie zijn ingesteld.",
                "Vraag of alles duidelijk is en sluit de AnyDesk-verbinding af; laat de "
                "klant zien dat de verbinding echt verbroken is.",
            ],
            tips=[
                "Het sessieverslag wordt automatisch opgeslagen als Markdown-bestand; "
                "handig voor je eigen administratie en voor een vervolgvraag van de klant.",
            ],
        ),
    ]
    return stappen


class Wizard:
    """Interactieve doorloop van het stappenplan (testbaar via invoer/uitvoer)."""

    def __init__(
        self,
        config: SetupConfig,
        stappen: Optional[list[Stap]] = None,
        invoer: InvoerFn = input,
        uitvoer: UitvoerFn = print,
        script_pad: str = "Office365Setup.ps1",
    ):
        self.config = config
        self.stappen = stappen if stappen is not None else bouw_stappen(config, script_pad)
        self._invoer = invoer
        self._uitvoer = uitvoer

    # -- helpers ----------------------------------------------------------

    def _toon_stap(self, nummer: int, stap: Stap) -> None:
        p = self._uitvoer
        kop = f"Stap {nummer}/{len(self.stappen)} — {stap.titel}"
        if stap.optioneel:
            kop += "  (optioneel)"
        p("")
        p("=" * len(kop))
        p(kop)
        p("=" * len(kop))
        p(f"Doel: {stap.doel}")
        p("")
        for i, actie in enumerate(stap.acties, 1):
            p(f"  {i}. {actie}")

    def _toon_tips(self, stap: Stap) -> None:
        if not stap.tips:
            self._uitvoer("  (geen extra tips bij deze stap)")
            return
        for tip in stap.tips:
            self._uitvoer(f"  💡 {tip}")

    # -- hoofdloop ---------------------------------------------------------

    def run(self) -> SessieResultaat:
        p = self._uitvoer
        p(f"Hulpsessie Microsoft 365 — {self.config.klantnaam or 'klant'} "
          f"({self.config.licentie.label})")
        p("Antwoord per stap: [k]laar, [o]verslaan, [t]ips, [n]otitie, [s]toppen.")

        resultaten: list[StapResultaat] = []
        afgebroken = False

        for nummer, stap in enumerate(self.stappen, 1):
            if afgebroken:
                resultaten.append(StapResultaat(stap, StapStatus.NIET_UITGEVOERD))
                continue

            self._toon_stap(nummer, stap)
            notities: list[str] = []

            while True:
                keuze = self._invoer("→ [k/o/t/n/s] ").strip().lower()
                if keuze in ("k", "klaar", "j", "ja"):
                    resultaten.append(StapResultaat(stap, StapStatus.KLAAR, notities))
                    break
                if keuze in ("t", "tips", "tip"):
                    self._toon_tips(stap)
                    continue
                if keuze in ("n", "notitie"):
                    notities.append(self._invoer("  notitie: ").strip())
                    continue
                if keuze in ("o", "overslaan"):
                    if stap.kritiek:
                        p("  Deze stap is verplicht: zonder toestemming van de klant "
                          "gaat de sessie niet verder.")
                        bevestig = self._invoer("  Sessie stoppen? [j/n] ").strip().lower()
                        if bevestig in ("j", "ja"):
                            resultaten.append(
                                StapResultaat(stap, StapStatus.NIET_UITGEVOERD, notities)
                            )
                            afgebroken = True
                            break
                        continue
                    resultaten.append(StapResultaat(stap, StapStatus.OVERGESLAGEN, notities))
                    break
                if keuze in ("s", "stop", "stoppen", "q"):
                    resultaten.append(
                        StapResultaat(stap, StapStatus.NIET_UITGEVOERD, notities)
                    )
                    afgebroken = True
                    break
                p("  Ongeldige keuze. Gebruik: [k]laar, [o]verslaan, [t]ips, "
                  "[n]otitie of [s]toppen.")

        p("")
        if afgebroken:
            p("Sessie gestopt. Het verslag bevat de stappen tot hier.")
        else:
            p("Alle stappen doorlopen — mooi werk! 🎉")
        return SessieResultaat(resultaten, afgebroken=afgebroken)
