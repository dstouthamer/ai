# Google-top-1-pagina's voor Klimaat Kampioen — de complete promptset

Deze promptset genereert landingspagina's voor [klimaatkampioen.nl](https://klimaatkampioen.nl)
die maximale kans maken op de bovenste posities in Google. De set bestaat uit
drie prompts die je na elkaar gebruikt:

| # | Prompt | Doel | Hoe vaak |
|---|--------|------|----------|
| 1 | Paginaplan | Bepaalt wélke pagina's je bouwt (zoekwoordenmatrix) | Eén keer |
| 2 | Masterprompt | Schrijft één complete, publicatieklare pagina | Per pagina |
| 3 | Kwaliteitscheck | Keurt de pagina vóór publicatie | Per pagina |

**Eerlijk vooraf:** geen enkele prompt kan positie 1 *garanderen* — dat hangt ook
af van concurrentie, domeinautoriteit, Google-reviews en sitetechniek. Wat deze
prompts wél doen: elke pagina exact laten aansluiten op de zoekintentie, uniek
en betrouwbaar maken (geen verzonnen feiten) en technisch compleet opleveren
(title, meta, structured data, interne links). Dat is het deel van SEO dat je
met content kunt winnen. Draai na publicatie `wp-seo-audit audit
https://klimaatkampioen.nl` om de technische kant te controleren.

---

## Stap 0 — Het feitenblok (eenmalig invullen)

Plak dit blok **bovenaan elke prompt**. Het voorkomt dat de AI feiten verzint:
alles wat de AI niet in dit blok vindt, moet als placeholder in de tekst komen.
Vul alleen in wat écht klopt.

```text
FEITENBLOK KLIMAAT KAMPIOEN
- Bedrijfsnaam: Klimaat Kampioen
- Website: https://klimaatkampioen.nl
- Vestigingsplaats: Apeldoorn
- Werkgebied: Apeldoorn en omgeving [INVULLEN: exacte plaatsen waar jullie werken]
- Diensten: zonnepanelen, thuisbatterijen, warmtepompen, airco's (koelen én
  verwarmen), laadpalen — voor particulier en zakelijk (kantoor, werkplaats,
  bedrijfsruimte)
- Aanpak: gratis adviesgesprek; we kijken naar de hele woning, niet naar één
  los product, en adviseren slimme combinaties (bijv. zonnepanelen + laadpaal,
  thuisbatterij bij bestaande panelen, warmtepomp naast bestaande cv)
- Telefoonnummer: [INVULLEN]
- E-mailadres: [INVULLEN]
- Adres: [INVULLEN]
- KvK-nummer: [INVULLEN]
- Certificeringen/erkenningen: [INVULLEN: bijv. F-gassen, InstallQ, Techniek NL]
- Merken die jullie installeren: [INVULLEN: bijv. Daikin, Mitsubishi, …]
- Reviewscore: [INVULLEN: score + platform + aantal reviews]
- Garanties: [INVULLEN: bijv. x jaar installatiegarantie]
- Jaren ervaring / aantal installaties: [INVULLEN]
- Openingstijden: [INVULLEN]

HARDE REGEL: gebruik uitsluitend feiten uit dit blok. Ontbreekt een gegeven,
schrijf dan [INVULLEN: …] in de tekst. Verzin nooit aantallen, reviewscores,
certificeringen, prijzen of klantnamen.
```

---

## Prompt 1 — Het paginaplan (zoekwoordenmatrix)

Hiermee bepaal je de complete paginastructuur in één keer. Voer dit uit vóór je
ook maar één pagina schrijft: zo voorkom je dubbele pagina's die elkaar in
Google beconcurreren.

```text
[PLAK HIER HET FEITENBLOK]

Je bent een senior SEO-specialist voor lokale installatiebedrijven in
Nederland. Maak een compleet paginaplan waarmee Klimaat Kampioen bovenaan
Google komt in zijn werkgebied.

CONTEXT
- Diensten: zonnepanelen, thuisbatterijen, warmtepompen, airco's, laadpalen.
- Werkgebied: de plaatsen uit het feitenblok. Neem ALLEEN plaatsen op waar het
  bedrijf echt werkt.
- Doel per pagina: precies één zoekintentie bedienen.

MAAK DRIE LIJSTEN
1. Dienstpagina's (pijlers): één sterke pagina per dienst,
   bijv. /warmtepomp-apeldoorn/.
2. Dienst × plaats-pagina's: alleen voor combinaties met echt zoekvolume én
   waar we een unieke lokale invulling kunnen geven. Maximaal
   [INVULLEN: bijv. 15] pagina's — liever 10 sterke dan 40 dunne.
3. Informatieve ondersteunende pagina's die kopers eerder in hun zoektocht
   vangen, bijv. "wat kost een warmtepomp", "thuisbatterij terugverdientijd",
   "airco als hoofdverwarming", "subsidie warmtepomp 2026". Deze linken naar de
   dienstpagina's.

GEEF PER PAGINA (als tabel)
| URL-slug | Paginatype | Primaire zoekterm | 2–4 secundaire zoektermen |
| Zoekintentie (commercieel/informatief) | Prioriteit (1–3) met één zin
waarom | Interne links (van/naar) |

REGELS
- Geen twee pagina's met dezelfde zoekintentie (dan samenvoegen).
- Geen doorway-pagina's: een plaats-pagina komt alleen in het plan als er iets
  unieks lokaals over te schrijven valt; zo niet, dan vangt de dienstpagina
  die plaats af.
- Prioriteer op commerciële waarde: warmtepomp en airco meestal boven laadpaal.
- Sluit af met de aanbevolen bouwvolgorde (eerst prioriteit 1).
```

---

## Prompt 2 — De masterprompt (één publicatieklare pagina)

Dit is de kern van de set. Vul de vier variabelen bovenaan in vanuit het
paginaplan en voer de prompt per pagina opnieuw uit.

```text
[PLAK HIER HET FEITENBLOK]

VARIABELEN VOOR DEZE PAGINA
- DIENST: [bijv. warmtepomp]
- PLAATS: [bijv. Apeldoorn]
- PRIMAIRE ZOEKTERM: [bijv. warmtepomp Apeldoorn]
- SECUNDAIRE ZOEKTERMEN: [uit het paginaplan]
- INTERNE LINKS: [3–5 URL's uit het paginaplan die op deze pagina thuishoren]
- LOKALE FEITEN: [optioneel: echte lokale feiten — recente projecten in de
  buurt, typische woningen/wijken, lokale samenwerkingen. Leeg = sectie weglaten]

Je bent een senior Nederlandse SEO-copywriter, gespecialiseerd in
duurzame installatietechniek. Schrijf één complete landingspagina voor
Klimaat Kampioen die de beste pagina van Nederland is voor de primaire
zoekterm: relevanter, concreter en eerlijker dan alles wat nu rankt.

VOOR WIE
Huiseigenaren (en mkb'ers) in en rond PLAATS die zich oriënteren op DIENST.
Ze willen weten: wat kost het, wat levert het op, hoe snel kan het, en is dit
bedrijf te vertrouwen. Schrijf op B1-niveau, in de je-vorm, korte zinnen,
korte alinea's. Geen superlatieven zonder bewijs, geen holle marketingtaal.

LEVER PRECIES DIT OP, IN DEZE VOLGORDE
1. SEO-titel — max 60 tekens, primaire zoekterm vooraan, prikkel om te
   klikken (bijv. prijs, snelheid of gratis advies).
2. Meta-description — 120–155 tekens, actieve zin, eindigt met een
   aansporing.
3. URL-slug — kort, kleine letters, koppeltekens.
4. H1 — één stuk, bevat de primaire zoekterm, maar is géén letterlijke kopie
   van de SEO-titel.
5. Paginatekst van 800–1200 woorden met deze opbouw:
   - Intro (max 80 woorden): geef direct antwoord op de zoekvraag en noem
     PLAATS. De lezer moet in 5 seconden weten dat hij goed zit.
   - H2 "DIENST in PLAATS": wat we leveren en voor welke situaties
     (type woning, bestaande installatie, zakelijk).
   - H2 over kosten en opbrengst: werk met realistische bandbreedtes en
     terugverdientijd, en markeer elk bedrag als [CONTROLEER: bedrag],
     want prijzen veranderen.
   - H2 over subsidies en regelingen: noem wat er speelt (zoals ISDE,
     btw-regels, salderen) maar markeer elke regeling als
     [CONTROLEER: actuele regeling 2026] — dit verandert per jaar.
   - H2 "Zo werkt het": onze aanpak in 4 stappen, van gratis adviesgesprek
     tot oplevering, gebaseerd op het feitenblok.
   - H2 "Waarom Klimaat Kampioen": alléén feiten uit het feitenblok
     (totaalaanpak, combinatie-advies, garanties, certificeringen).
   - Alleen als LOKALE FEITEN zijn ingevuld: H2 met lokale sectie. Nooit
     nep-lokaal ("in het mooie PLAATS…") — dan liever geen lokale sectie.
   - H2 "Veelgestelde vragen": 5–7 vragen die mensen echt stellen over
     DIENST (kosten, geluid, vergunning, levertijd, onderhoud, combinaties
     met andere installaties), antwoorden van 40–80 woorden.
   - Slot met call-to-action: gratis adviesgesprek, telefoonnummer
     [INVULLEN] en knoptekst.
6. JSON-LD structured data — geldige JSON in één codeblok:
   LocalBusiness (met placeholders voor adres/telefoon), Service voor
   DIENST met areaServed PLAATS, en FAQPage met exact de vragen en
   antwoorden uit de FAQ-sectie.
7. Interne links — verwerk de opgegeven INTERNE LINKS op natuurlijke plekken
   in de tekst en lever de lijst met gebruikte ankerteksten.
8. Afbeeldingen — 3 suggesties met bestandsnaam en alt-tekst (beschrijvend,
   met dienst en plaats waar dat natuurlijk is).
9. Knop- en CTA-teksten — 2 varianten.

SEO-REGELS
- Primaire zoekterm: in titel, H1, intro, één H2 en het slot — verder alleen
  waar het natuurlijk leest. Geen keyword stuffing.
- Secundaire zoektermen: verwerk ze in H2's/H3's en lopende tekst, alleen
  waar ze kloppen.
- Uniekheid: minimaal 40% van de tekst moet specifiek zijn voor deze
  dienst-plaats-combinatie. Hergebruik geen zinnen die net zo goed op een
  zusterpagina kunnen staan.
- Eerlijkheid boven ranking: geen verzonnen cijfers, reviews, projecten of
  garanties. Twijfel je, gebruik [INVULLEN] of [CONTROLEER].
- Schrijf voor de lezer, niet voor Google: elke sectie moet een echte vraag
  beantwoorden.
```

---

## Prompt 3 — De kwaliteitscheck (vóór publicatie)

Laat elke gegenereerde pagina keuren vóór je hem in WordPress zet. Plak er een
eerder gemaakte zusterpagina bij, zodat de check ook duplicaat-content vangt.

```text
Je bent een strenge SEO-reviewer. Hieronder staan (A) een conceptpagina en
(B) een al bestaande zusterpagina van dezelfde site. Keur pagina A.

CONTROLEER EN RAPPORTEER PER PUNT (✓ / ✗ met uitleg):
1. Zoekintentie: beantwoordt de intro binnen 80 woorden de zoekvraag?
2. Titel ≤ 60 tekens en meta-description 120–155 tekens, beide met de
   primaire zoekterm?
3. Kopstructuur: één H1, logische H2/H3-hiërarchie?
4. Uniekheid: welke zinnen of secties overlappen inhoudelijk met pagina B?
   Noem ze letterlijk. Meer dan ~30% overlap = afkeuren.
5. Feiten: staan er cijfers, reviews, certificeringen of claims in die NIET
   als [INVULLEN]/[CONTROLEER] zijn gemarkeerd en niet uit het feitenblok
   komen? Zo ja: afkeuren.
6. Keyword stuffing: leest de tekst overal natuurlijk voor?
7. JSON-LD: is de JSON geldig en matcht de FAQPage exact met de FAQ-tekst?
8. Interne links: 3–5 stuks, met beschrijvende ankerteksten?
9. B1-leesbaarheid: markeer zinnen langer dan ~20 woorden of met jargon.
10. CTA: is de vervolgstap concreet en laagdrempelig?

EINDOORDEEL: "PUBLICEREN" of "EERST AANPASSEN", met de concrete wijzigingen
in volgorde van belangrijkheid.

--- PAGINA A (concept) ---
[plak hier]

--- PAGINA B (zusterpagina) ---
[plak hier]
```

---

## Werkwijze in het kort

1. Vul het feitenblok één keer volledig in (echte gegevens, geen gokwerk).
2. Draai **Prompt 1** → je krijgt het paginaplan. Beoordeel het zelf: kloppen
   de plaatsen, mis je een dienst?
3. Per pagina uit het plan: draai **Prompt 2**, daarna **Prompt 3** met een
   zusterpagina erbij. Pas aan tot het oordeel "PUBLICEREN" is.
4. Vervang vóór publicatie alle `[INVULLEN]`- en `[CONTROLEER]`-markeringen
   door echte, gecontroleerde gegevens — vooral subsidiebedragen en prijzen.
5. Publiceer in WordPress, zet de pagina in het menu of de footer (geen
   weespagina's) en dien de URL in via Google Search Console.
6. Draai `wp-seo-audit audit https://klimaatkampioen.nl` en los de
   bevindingen op.

## Wat deze prompts níet voor je regelen

- **Google-reviews en het Google Bedrijfsprofiel** — voor lokale zoekopdrachten
  ("airco apeldoorn") weegt het kaartblok zwaar. Houd het bedrijfsprofiel
  actueel en vraag klanten actief om reviews.
- **Backlinks en vermeldingen** — lokale kranten, brancheverenigingen,
  leveranciers die installateurs vermelden.
- **Sitesnelheid en techniek** — daarvoor is de `wp-seo-audit`-tool in deze
  repository.
- **Actualiteit** — subsidieregelingen en prijzen veranderen; plan een
  halfjaarlijkse controle van alle pagina's.
