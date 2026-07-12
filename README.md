# ai — tools

Deze repository bevat zelfstandige Nederlandstalige tools:

| Tool | Wat het doet | Documentatie |
|---|---|---|
| **wp-seo-audit** | SEO-audit voor WordPress met verbeterplan en (na goedkeuring) automatische fixes | hieronder |
| **office365-setup** | Hulpsessie-bot: begeleidt het inloggen, downloaden en instellen van Microsoft 365 bij een klant via AnyDesk — vraagt nooit om wachtwoorden | [`docs/OFFICE365.md`](docs/OFFICE365.md) |

```bash
pip install -e .   # installeert beide console-commando's
office365-setup sessie
wp-seo-audit audit https://jouwsite.nl
```

---

# wp-seo-audit

**SEO-audit voor WordPress-sites — met een geprioriteerd verbeterplan en, na jouw
expliciete goedkeuring, automatische doorvoering via de WordPress REST API.**

Werkt voor elk type website: webshop, lead-generatie, lokaal bedrijf, blog,
portfolio, nieuws of SaaS. Het programma herkent het sitetype automatisch en
past prioriteiten daarop aan (een webshop zonder `Product`-schema is bijvoorbeeld
ernstiger dan een blog zonder).

> Gebouwd als één zelfstandige Python-tool. Alleen `requests`, `beautifulsoup4`
> en `lxml` nodig. De optionele AI-tekstsuggesties gebruiken de Claude API.

---

## Wat het doet

1. **Crawlt** je site (respecteert `robots.txt`, leest je sitemaps).
2. **Herkent het sitetype** op basis van signalen in de pagina's.
3. **Detecteert WordPress** en je SEO-plugin (Yoast, Rank Math, SEOPress, AIOSEO).
4. **Draait 60+ checks** over techniek, on-page, content, afbeeldingen, links,
   structured data, social en performance.
5. **Levert een rapport** (Markdown) en een **verbeterplan** (JSON), geprioriteerd
   op impact en inspanning, met quick wins bovenaan.
6. **Voert fixes uit** — titels, meta-descriptions en alt-teksten — via de REST
   API, maar **pas nadat jij ze hebt goedgekeurd**, met verificatie en een
   rollback-log.

## Installatie

```bash
git clone https://github.com/dstouthamer/ai.git
cd ai
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
# of, zonder installatie:
pip install -r requirements.txt
```

Optioneel voor AI-tekstsuggesties:

```bash
pip install -e ".[ai]"
export ANTHROPIC_API_KEY=sk-ant-...
```

## Gebruik

### 1. Audit uitvoeren

```bash
wp-seo-audit audit https://jouwsite.nl
# of, zonder console-script:
python -m wp_seo_audit audit https://jouwsite.nl
```

Nuttige opties:

| Optie | Betekenis |
|---|---|
| `--max-pages 300` | crawl meer pagina's (standaard 150) |
| `--site-type webshop` | forceer het sitetype in plaats van autodetectie |
| `--no-external` | sla controle van externe links over (sneller) |
| `--ai-suggest` | betere titel/description-voorstellen via Claude |
| `--out-dir rapporten` | schrijf rapport, plan en logs naar een map |
| `--delay 1.0` | wees vriendelijker voor de server |
| `--quiet` | geen per-pagina voortgang |

Resultaat: een samenvatting in de terminal plus twee bestanden:

- `audit-<host>-<datum>.md` — het leesbare rapport;
- `plan-<host>-<datum>.json` — het machine-leesbare verbeterplan (input voor `fix`).

### 2. (Eenmalig) de bridge-plugin installeren

SEO-title en meta-description staan in *beschermde* postmeta van je SEO-plugin.
WordPress laat die standaard niet via de REST API schrijven. De meegeleverde
mini-plugin maakt precies die velden schrijfbaar voor gebruikers met
bewerkrechten — en niets anders.

```bash
wp-seo-audit bridge --out-dir bridge
```

Volg `bridge/BRIDGE-INSTALLATIE.txt` (plaats het bestand in
`wp-content/mu-plugins/`). **Alt-teksten van afbeeldingen werken ook zonder de
bridge**, want die zijn native REST-schrijfbaar.

> All in One SEO bewaart SEO-meta in een eigen databasetabel; die title/description
> kan de tool niet automatisch aanpassen (dat meldt hij eerlijk). Alt-teksten wel.

### 3. Fixes doorvoeren (na goedkeuring)

Maak in WordPress een **Application Password** aan
(*Gebruikers → Profiel → Applicatiewachtwoorden*) voor een account met minimaal
de rol Redacteur.

```bash
# eerst zien wat er zou gebeuren, zonder iets te schrijven:
wp-seo-audit fix plan-jouwsite.nl-20260712-1200.json --dry-run

# echt uitvoeren, met per fix een ja/nee-vraag:
wp-seo-audit fix plan-jouwsite.nl-20260712-1200.json --user redacteur

# controleer alleen verbinding + bridge:
wp-seo-audit fix plan.json --check
```

Per fix zie je de huidige en de voorgestelde waarde en kies je
`[j]a / [n]ee / [a]lles / [b]ewerk / [s]top / [q]uit`. Credentials kun je ook via
omgevingsvariabelen geven (`WP_USER`, `WP_APP_PASSWORD`).

Elke uitgevoerde wijziging wordt geverifieerd (opnieuw opgehaald) en gelogd in
`rollback-<host>-<datum>.json`.

### 4. Terugdraaien

```bash
wp-seo-audit rollback rollback-jouwsite.nl-20260712-1210.json --user redacteur
```

## Veiligheid en zorgvuldigheid

- **Niets wordt geschreven zonder jouw expliciete goedkeuring.** `--dry-run`
  schrijft nooit; interactief bevestig je per fix; `--yes-all` bevestig je bewust vooraf.
- **Drift-bescherming:** vóór elke schrijfactie haalt de tool de actuele waarde op.
  Is die sinds de audit veranderd, dan wordt de fix overgeslagen in plaats van je
  recente werk te overschrijven.
- **Verificatie:** na het schrijven wordt de waarde teruggelezen; lukte het opslaan
  niet (bijv. beschermde meta zonder bridge), dan hoor je dat.
- **Rollback:** elke run levert een logbestand waarmee je alles terugdraait.
- **Alleen lezen tijdens de audit:** de audit-fase doet uitsluitend GET/HEAD-requests.

## Wat de checks dekken

**Techniek** — HTTPS, http→https-redirect, mixed content, www-consistentie,
noindex, `robots.txt`, sitemaps (bestaan, parsebaarheid, dode URL's), canonicals,
viewport, `lang`, charset, favicon, soft-404, redirectketens, hreflang.

**On-page** — titels en meta-descriptions (ontbrekend/te lang/te kort/dubbel),
H1's, koppenhiërarchie, URL-vriendelijkheid.

**Content** — dunne content (drempel per sitetype), duplicaat-content,
placeholder-tekst.

**Afbeeldingen** — ontbrekende alt-teksten, kapotte afbeeldingen, te grote
bestanden, verouderde formaten, ontbrekende lazy-loading.

**Links** — kapotte interne en externe links, weespagina's, te diepe pagina's,
interne nofollows, generieke ankerteksten.

**Structured data** — ontbrekende/ongeldige JSON-LD, verwachte schematypen per
sitetype, breadcrumbs, LocalBusiness-volledigheid.

**Social** — Open Graph, OG-afbeelding, Twitter Cards.

**Performance** — serverresponstijd, compressie, HTML-grootte, aantal assets,
cache-headers *(indicatoren; geen volledige Core Web Vitals)*.

**WordPress** — ontbrekende SEO-plugin, REST-beschikbaarheid, versielek,
open XML-RPC, gebruikers-enumeratie.

## Ontwikkeling

```bash
pip install -e ".[dev]"
pytest
```

De interne architectuur staat in [`docs/SPEC.md`](docs/SPEC.md).

## Licentie

MIT.
