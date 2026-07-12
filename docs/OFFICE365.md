# office365-setup — hulpsessie-bot voor Microsoft 365 via AnyDesk

Een interactieve assistent voor computerhulp op afstand: je helpt een klant
via AnyDesk met het **inloggen bij Microsoft, downloaden, installeren en
instellen van Microsoft 365 (Office)**. De bot leidt je stap voor stap door
de sessie, genereert een kant-en-klaar installatiescript voor de klant-pc en
schrijft achteraf een sessieverslag voor je administratie.

## Uitgangspunten (bewust ingebouwd)

1. **Toestemming en transparantie.** De sessie begint pas na expliciete
   toestemming van de klant. De klant kijkt de hele sessie mee (geen
   privacymodus) en kan op elk moment de verbinding verbreken.
2. **Nooit wachtwoorden.** De bot, het gegenereerde script en het verslag
   vragen of bewaren nooit inloggegevens. De klant typt e-mailadres,
   wachtwoord en verificatiecodes altijd zelf, in de officiële
   Microsoft-vensters. De wizard herinnert je eraan om weg te kijken.
3. **Alleen officiële bronnen.** AnyDesk komt van anydesk.com, de
   Office-installatie rechtstreeks van Microsofts CDN
   (`https://officecdn.microsoft.com/pr/wsus/setup.exe`) via de officiële
   Office Deployment Tool. Geen mirrors, geen downloads van derden.
4. **Nette afronding.** De afsluitstap ruimt op en verwijdert eventuele
   onbeheerde AnyDesk-toegang die tijdens de sessie is ingesteld.

## Installatie

```bash
git clone https://github.com/dstouthamer/ai.git
cd ai
pip install -e .
```

Geen extra afhankelijkheden: de tool gebruikt alleen de Python-standaardbibliotheek.

## Gebruik

### Interactieve hulpsessie (aanrader)

```bash
office365-setup sessie
# of zonder installatie:
python -m office365_setup sessie
```

De bot vraagt de klantnaam en licentie, zet het installatiescript klaar en
loopt daarna de stappen met je door. Per stap antwoord je:

| Toets | Betekenis |
|---|---|
| `k` | stap is klaar |
| `o` | stap overslaan (optionele stappen) |
| `t` | toon probleemoplossing-tips bij deze stap |
| `n` | notitie toevoegen (komt in het verslag) |
| `s` | sessie stoppen |

Aan het einde staat er een `sessieverslag-<klant>-<datum>.md` in de
uitvoermap, met de status van elke stap, je notities en een nazorg-checklist.

### Alleen de bestanden genereren

```bash
office365-setup scripts --licentie familie --klant "Mevrouw Jansen"
```

Dit schrijft drie bestanden naar `office365-sessie/`:

- **`Office365Setup.ps1`** — het enige bestand dat naar de klant-pc hoeft
  (via AnyDesk → bestandsoverdracht). Het controleert Windows-versie,
  schijfruimte en bestaande Office-installaties, downloadt de installatie
  bij Microsoft en toont de voortgang op het scherm van de klant. Op de
  klant-pc, in PowerShell **als administrator**:

  ```powershell
  powershell -ExecutionPolicy Bypass -File .\Office365Setup.ps1
  ```

- **`configuration.xml`** — de Office Deployment Tool-configuratie, ter
  referentie (zit al ingebed in het script).
- **`INSTRUCTIES.txt`** — spiekbriefje voor jou als helper.

### Stappenplan lezen of printen

```bash
office365-setup checklist --licentie business-standard
```

## Opties

| Optie | Betekenis |
|---|---|
| `--klant "Naam"` | klantnaam voor script en verslag |
| `--licentie …` | zie de licentietabel hieronder |
| `--taal nl-nl` | Office-taal (ook bv. `en-us` of `MatchOS`) |
| `--32-bits` | 32-bits installatie (standaard 64-bits) |
| `--kanaal current` | update-kanaal: `current`, `monthly-enterprise`, `semi-annual` |
| `--zonder APP` | app uitsluiten, herhaalbaar (standaard: `Groove`, `Lync`) |
| `--behoud-oude-office` | oude MSI-Office niet automatisch laten verwijderen |
| `--out-dir MAP` | uitvoermap (standaard `office365-sessie`) |

## Licenties

| `--licentie` | Abonnement | Desktop-apps | ODT-product-ID |
|---|---|---|---|
| `familie` | Microsoft 365 Family (Gezin) | ja | `O365HomePremRetail` |
| `personal` | Microsoft 365 Personal | ja | `O365HomePremRetail` |
| `business-basic` | Business Basic | **nee — alleen web** | – |
| `business-standard` | Business Standard | ja | `O365BusinessRetail` |
| `business-premium` | Business Premium | ja | `O365BusinessRetail` |
| `apps-business` | Microsoft 365-apps voor bedrijven | ja | `O365BusinessRetail` |
| `apps-enterprise` | Microsoft 365-apps voor ondernemingen (E3/E5) | ja | `O365ProPlusRetail` |

Bij **Business Basic** genereert de tool bewust géén installatiescript (er
valt niets te installeren); de wizard schakelt naar de web-route: werken op
https://www.office.com, eventueel met de Office-webapps als Edge-app.

## De stappen van de sessie

1. **Toestemming en afspraken** *(verplicht — zonder toestemming stopt de sessie)*
2. **Verbinding maken via AnyDesk** — officiële download, klant accepteert zelf
3. **Systeem en licentie controleren** — Windows-versie, schijfruimte, oude Office
4. **Microsoft-account en inloggen** — de klant logt zélf in op office.com
5. **Downloaden en installeren** — via het gegenereerde script of via office.com
   *(of: **Web-apps instellen** bij Business Basic)*
6. **Activeren** — Word openen, klant meldt zich aan, "Product geactiveerd"
7. **Outlook: e-mail instellen** *(optioneel)*
8. **OneDrive: bestanden en back-up** *(optioneel)*
9. **Afronden en opruimen** — controle, opruimen, AnyDesk-toegang verwijderen

Elke stap heeft ingebouwde probleemoplossing-tips (toets `t`), onder andere
voor: verkeerd accounttype (persoonlijk vs. werk/school), vergeten
wachtwoord, tweestapsverificatie, installatiefouten 30015/30088,
"Niet-gelicentieerd product" en de limiet van 5 apparaten per abonnement.

## Veelgestelde vragen

**Waarom een PowerShell-script in plaats van "Apps installeren" op office.com?**
Beide kunnen — de wizard noemt de office.com-route als alternatief. Het
script heeft als voordeel dat het vooraf systeemchecks doet, altijd de juiste
editie/taal installeert, oude MSI-versies netjes opruimt (`RemoveMSI`) en een
logboek achterlaat in `%TEMP%\Office365Setup`.

**Waarom staat er geen AnyDesk-automatisering in?**
Bewust. Het overnemen van een scherm hoort een handeling te zijn die de
klant ziet en accepteert. De bot begeleidt de menselijke handelingen; hij
neemt ze niet over.

**Kan het script stuk op een trage verbinding?**
De installatie streamt van Microsofts CDN en kan 10–30 minuten duren. Bij
een mislukking toont het script de meest voorkomende oplossingen en staat
alles in het logboek.

## Ontwikkeling

```bash
pip install -e ".[dev]"
pytest tests/test_office365.py
```
