# Google Ads-team — virtueel specialistenteam met 30 jaar ervaring

Een team van vier AI-specialisten voor Claude Code, met **samen 30 jaar
Google Ads-ervaring**. Elk teamlid is een subagent met een eigen vakgebied,
werkwijze en (Nederlandse) marktkennis. Het commando `/google-ads-team`
stuurt het voltallige team aan en levert één integraal, geprioriteerd advies.

## Het team

| Teamlid | Rol | Ervaring | Vakgebied |
|---|---|---|---|
| **Ruben** (`google-ads-strateeg`) | Teamlead & strateeg | 12 jaar | Accountstructuur, budgetverdeling, biedstrategieën, keuze campagnetypen (Search, PMax, Demand Gen), synthese van het teamadvies |
| **Sanne** (`google-ads-search-specialist`) | Search-specialist | 8 jaar | Zoekwoordonderzoek, matchtypes, negatieve zoekwoorden, zoektermenrapporten, kwaliteitsscore |
| **Thomas** (`google-ads-copywriter`) | Copywriter | 6 jaar | Responsieve zoekadvertenties (RSA's), advertentie-assets, message match met de landingspagina |
| **Femke** (`google-ads-analist`) | Data-analist | 4 jaar | Conversiemeting, GA4, Consent Mode v2, verbeterde conversies, rapportage-interpretatie, experimenten |

**Totaal: 30 jaar ervaring.**

## Gebruik

Open Claude Code in deze repository. De agents en het commando worden dan
automatisch geladen vanuit `.claude/agents/` en `.claude/commands/`.

### Het hele team raadplegen

```
/google-ads-team Ik wil leads voor mijn isolatiebedrijf in Utrecht, budget €1.500 per maand, nog geen account.
```

Het commando doet dan:

1. **Intake** — ontbrekende basisinformatie (aanbod, doel, budget, huidige
   situatie) wordt eerst uitgevraagd.
2. **Parallel advies** — Sanne, Thomas en Femke werken tegelijk aan
   zoekwoorden, advertentieteksten en de meetcheck.
3. **Synthese** — teamlead Ruben smeedt alles tot één geprioriteerd plan
   met concrete bedragen en een 90-dagenplanning.
4. **Oplevering** — kernadvies, volledig plan en direct bruikbare
   deliverables (zoekwoordenlijst, negatievenlijst, advertentieteksten,
   meet-acties).

### Eén specialist raadplegen

Vraag er gewoon om in een normale prompt, bijvoorbeeld:

```
Laat de google-ads-copywriter RSA-teksten schrijven voor mijn advertentiegroep "spouwmuurisolatie".
```

```
Laat de google-ads-analist deze GA4/Ads-situatie beoordelen: <beschrijving of export>
```

Claude Code kiest de juiste subagent op basis van de beschrijving; je kunt
de agent ook expliciet bij naam noemen.

### Met live accountdata werken (Google Ads API)

Via de meegeleverde CLI `google-ads-team` haalt het team échte accountdata
op en kan het — na jouw goedkeuring — wijzigingen doorvoeren. Eenmalige
installatie en credentials: zie [GOOGLE-ADS-API.md](GOOGLE-ADS-API.md).

```bash
pip install -e ".[ads]"
google-ads-team export --customer 123-456-7890     # accountdata → CSV's
```

Laat het team de export daarna analyseren:

```
/google-ads-team Beoordeel de export in ads-export-1234567890-20260721-1200/
```

Een handmatige CSV-export (via *Rapporten* of Google Ads Editor) in een map
zetten en daarnaar verwijzen werkt ook.

### Wijzigingen doorvoeren

Het team levert zijn voorstellen als een plan-bestand
(`google-ads-plan-<datum>.json`). Dat voer je bewust zelf uit:

```bash
google-ads-team apply google-ads-plan-20260721.json --dry-run   # eerst kijken
google-ads-team apply google-ads-plan-20260721.json             # per actie j/n
google-ads-team rollback rollback-ads-<...>.json                # terugdraaien
```

## Wat het team wel en niet doet

- ✅ Strategie, structuurvoorstellen, zoekwoorden- en negatievenlijsten,
  kant-en-klare advertentieteksten, meetchecklists, analyse van live
  accountdata via de API.
- ✅ Wijzigingen voorbereiden als plan-bestand (negatieven, budgetten,
  pauzeren, nieuwe RSA's — die laatste standaard gepauzeerd).
- ❌ Het team schrijft **nooit rechtstreeks** in je account: elke wijziging
  loopt via `google-ads-team apply`, waar jij per actie ja of nee zegt, met
  verificatie en een rollback-log. Jij houdt altijd de laatste controle.

## Onderhoud

- De persona's en vakkennis staan per agent in `.claude/agents/*.md` —
  pas ze daar aan (bijv. branchespecifieke kennis toevoegen).
- De teamworkflow staat in `.claude/commands/google-ads-team.md`.
- Houd de vakkennis actueel: Google wijzigt beleid en campagnetypen
  regelmatig; de agents mogen via websearch actuele informatie opzoeken.
