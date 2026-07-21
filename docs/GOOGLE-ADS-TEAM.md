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

### Met een export uit Google Ads werken

Zet een CSV-export (campagnes, zoekwoorden of zoektermen — via *Rapporten*
of Google Ads Editor) in de map waarin je Claude Code draait en verwijs
ernaar:

```
/google-ads-team Beoordeel mijn bestaande account, de exports staan in ./exports/
```

Het team leest de bestanden en benoemt concreet waar geld weglekt en wat
de grootste kansen zijn.

## Wat het team wel en niet doet

- ✅ Strategie, structuurvoorstellen, zoekwoorden- en negatievenlijsten,
  kant-en-klare advertentieteksten, meetchecklists, interpretatie van
  exports en rapporten.
- ❌ Het team heeft **geen koppeling met de Google Ads API** en voert dus
  zelf geen wijzigingen door in je account. Alles wat het oplevert, zet je
  zelf (of je bureau) in Google Ads — bewust, zodat jij altijd de laatste
  controle houdt.

## Onderhoud

- De persona's en vakkennis staan per agent in `.claude/agents/*.md` —
  pas ze daar aan (bijv. branchespecifieke kennis toevoegen).
- De teamworkflow staat in `.claude/commands/google-ads-team.md`.
- Houd de vakkennis actueel: Google wijzigt beleid en campagnetypen
  regelmatig; de agents mogen via websearch actuele informatie opzoeken.
