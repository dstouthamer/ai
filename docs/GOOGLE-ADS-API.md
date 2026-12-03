# Google Ads API-koppeling — installatie en gebruik

De CLI `google-ads-team` verbindt het [virtuele Google Ads-team](GOOGLE-ADS-TEAM.md)
met je echte account: **exporteren** (alleen-lezen, voor analyse door het team)
en **toepassen** van een goedgekeurd plan (met bevestiging per actie, verificatie
en een rollback-log).

```
google-ads-team setup              # schrijf google-ads.yaml-template
google-ads-team setup --oauth      # haal een refresh token op
google-ads-team check              # test de verbinding
google-ads-team export             # accountdata → CSV's + samenvatting (alleen-lezen)
google-ads-team apply plan.json    # voer een plan uit (na goedkeuring per actie)
google-ads-team rollback log.json  # draai een eerdere run terug
```

## Installatie

```bash
pip install -e ".[ads]"
```

## Eenmalig: toegang tot de API regelen

Je hebt vier waarden nodig in `google-ads.yaml`. Zo kom je eraan:

### 1. Developer token

1. Log in op je **manageraccount (MCC)** op https://ads.google.com — heb je er
   geen, maak er gratis één aan via https://ads.google.com/home/tools/manager-accounts/
   en koppel je gewone account eraan.
2. Ga naar **Beheer → API-centrum** en vraag een developer token aan.
3. Een token met "Basic access" (aan te vragen via het formulier in het
   API-centrum) is genoeg voor je eigen accounts. Met "Test account access"
   kun je alleen testaccounts benaderen.

### 2 & 3. OAuth client_id en client_secret

1. Ga naar https://console.cloud.google.com/ en maak (of kies) een project.
2. **API's en services → Bibliotheek** → zoek "Google Ads API" → **Inschakelen**.
3. **API's en services → OAuth-toestemmingsscherm**: configureer als extern,
   voeg jezelf toe als testgebruiker (publiceren hoeft niet).
4. **API's en services → Inloggegevens → Inloggegevens maken →
   OAuth-client-ID** → type **Desktop-app**.
5. Noteer de client-ID en het clientgeheim.

### 4. Refresh token

```bash
google-ads-team setup                     # schrijft google-ads.yaml (template)
google-ads-team setup --oauth             # opent de browser lokaal
google-ads-team setup --oauth --manual    # zonder browser: URL klikken en code terugplakken
```

Log in met het Google-account dat toegang heeft tot je Ads-account (of je MCC).
Gebruik `--manual` op een server of in een remote sessie (zoals Claude Code op
het web): je krijgt een inlog-URL, logt zelf in en plakt de redirect-URL terug.
Bestaat `google-ads.yaml` al, dan worden `client_id`, `client_secret` en
`refresh_token` er automatisch in gezet.

### Invullen en testen

Vul `google-ads.yaml` in. Benader je het account via een MCC, zet dan ook
`login_customer_id` (het MCC-ID, zonder streepjes). Test daarna:

```bash
google-ads-team check --customer 123-456-7890
```

Het klant-ID staat rechtsboven in Google Ads. Je kunt het ook als
omgevingsvariabele zetten: `export GOOGLE_ADS_CUSTOMER_ID=1234567890`.

> **Veiligheid**: `google-ads.yaml` bevat geheimen en staat daarom in
> `.gitignore`. Commit het nooit; deel het met niemand.

## Exporteren (alleen-lezen)

```bash
google-ads-team export --customer 123-456-7890 --days 30
```

Schrijft naar `ads-export-<account>-<datum>/`:

| Bestand | Inhoud |
|---|---|
| `campagnes.csv` | status, type, biedstrategie, budget, kosten, conversies, vertoningsaandeel |
| `advertentiegroepen.csv` | prestaties per advertentiegroep |
| `zoekwoorden.csv` | zoekwoorden met matchtype, kwaliteitsscore en prestaties |
| `zoektermen.csv` | daadwerkelijke zoektermen (waar het geld echt heengaat) |
| `advertenties.csv` | RSA's met koppen, beschrijvingen en advertentiesterkte |
| `negatieve-zoekwoorden.csv` | negatieve zoekwoorden per campagne |
| `conversieacties.csv` | conversieacties met status, categorie en telling |
| `samenvatting.md` | accountgegevens en overzicht van de export |

Laat het team de export analyseren:

```
/google-ads-team Beoordeel de export in ads-export-1234567890-20260721-1200/
```

## Plan toepassen (schrijven — alleen na jouw goedkeuring)

Het team levert zijn voorstellen als `google-ads-plan-<datum>.json`.
Ondersteunde acties:

| Actie | Doet |
|---|---|
| `add_negative_keyword` | negatief zoekwoord toevoegen aan een campagne |
| `pause_keyword` | een zoekwoord pauzeren |
| `pause_campaign` / `enable_campaign` | campagne pauzeren of inschakelen |
| `set_campaign_budget` | dagbudget wijzigen (in euro's) |
| `add_responsive_search_ad` | nieuwe RSA toevoegen (standaard **gepauzeerd**) |

```bash
# eerst kijken wat er zou gebeuren, zonder iets te schrijven:
google-ads-team apply google-ads-plan-20260721.json --dry-run

# echt uitvoeren, met per actie een ja/nee-vraag:
google-ads-team apply google-ads-plan-20260721.json
```

Per actie zie je de huidige situatie en kies je
`[j]a / [n]ee / [a]lles / [s]top`. Elke wijziging wordt na het schrijven
**teruggelezen ter verificatie** en vastgelegd in
`rollback-ads-<account>-<datum>.json`.

## Terugdraaien

```bash
google-ads-team rollback rollback-ads-1234567890-20260721-1210.json
```

Draait de uitgevoerde acties in omgekeerde volgorde terug (toegevoegde
negatieven en RSA's worden verwijderd, statussen en budgetten hersteld).

## Voorbeeld van een plan

```json
{
  "version": 1,
  "customer_id": "1234567890",
  "created": "2026-07-21",
  "notes": "Quick wins uit de teamanalyse van 21 juli",
  "actions": [
    {
      "type": "add_negative_keyword",
      "campaign_id": 111111,
      "text": "gratis",
      "match_type": "BROAD",
      "reason": "€42 uitgegeven aan 'gratis'-zoektermen zonder één conversie"
    },
    {
      "type": "set_campaign_budget",
      "campaign_id": 111111,
      "amount_eur": 25.0,
      "reason": "Winstgevende campagne is beperkt door budget"
    },
    {
      "type": "add_responsive_search_ad",
      "ad_group_id": 222222,
      "final_url": "https://voorbeeld.nl/warmtepomp",
      "headlines": ["Warmtepomp nodig?", "Binnen 48 uur offerte", "Erkend installateur"],
      "descriptions": [
        "Vraag vrijblijvend een offerte aan.",
        "Vakkundig geïnstalleerd, inclusief subsidieadvies."
      ],
      "status": "PAUSED",
      "reason": "Huidige RSA heeft maar 5 koppen; nieuwe variant ter review"
    }
  ]
}
```
