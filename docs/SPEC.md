# wp-seo-audit — architectuurspecificatie

Interne specificatie voor ontwikkelaars. De bron van waarheid voor datatypen is
`wp_seo_audit/models.py`; voor HTTP `wp_seo_audit/http.py`; voor URL-helpers
`wp_seo_audit/urlutils.py`; voor de check-interface `wp_seo_audit/checks/base.py`.
**Lees die bestanden eerst.**

## Overzicht

```
wp-seo-audit audit <url>      → crawlt site → draait checks → rapport (MD) + plan (JSON)
wp-seo-audit fix <plan.json>  → toont fixes → vraagt goedkeuring → schrijft via WP REST API (+ rollback-log)
wp-seo-audit bridge           → genereert mu-plugin die SEO-meta REST-schrijfbaar maakt
wp-seo-audit rollback <log>   → draait eerder uitgevoerde fixes terug
```

Pijplijn van `audit`:
1. `crawler.crawl(...)` → pagina's, robots.txt, sitemaps
2. `site_type.detect(...)` → sitetype + confidence (tenzij `--site-type` is meegegeven)
3. `wp_detect.detect_wordpress(...)` → `WPInfo` (HTML- + REST-probes)
4. `checks.run_all(ctx)` → `list[Finding]`
5. `suggest`/`ai_suggest` vult `FixTarget.proposed` waar leeg
6. `report` → terminal-samenvatting, `audit-<host>-<datum>.md`, `plan-<host>-<datum>.json`

## Stijlregels (alle modules)

- Alle gebruikersgerichte tekst (titles, descriptions, recommendations, CLI-output) in **helder Nederlands**, geen jargon zonder uitleg.
- Bundel hetzelfde probleem over meerdere pagina's in ÉÉN `Finding` (URL's in `urls`).
- Beschrijvingen noemen het aantal getroffen pagina's en 2–3 concrete voorbeelden.
- Geen module mag de audit laten crashen: verwachte fouten (netwerk, parsefouten) netjes afhandelen.
- Alleen stdlib + requests + bs4 + lxml. Geen extra dependencies.
- Type hints overal; docstrings op publieke functies.

## Module-contracten

### `wp_seo_audit/crawler.py`

```python
@dataclass
class CrawlResult:
    pages: list[PageData]           # alle bezochte URL's (ook 4xx/5xx/redirect-eindpunten/netwerkfouten)
    robots_txt: str | None          # inhoud, None als niet opgehaald/404
    robots_status: int              # 0 = netwerkfout
    robots_parser: object | None    # urllib.robotparser.RobotFileParser of None
    sitemaps: list[SitemapInfo]
    sitemap_urls: set[str]          # alle unieke loc-URL's uit alle (child-)sitemaps

def crawl(base_url: str, http: HttpClient, config: AuditConfig,
          on_progress: Callable[[str], None] | None = None) -> CrawlResult
```

Gedrag:
- `base_url` is al genormaliseerd (`urlutils.normalize_base`). Start bij `base_url + "/"`.
- Haal `robots.txt` op; parse met `urllib.robotparser`. Bij `config.respect_robots`:
  sla door robots verboden URL's over (User-agent: * volstaat), maar **de homepage altijd crawlen**.
- Sitemap-ontdekking: `Sitemap:`-regels uit robots.txt, anders `/sitemap.xml`, `/sitemap_index.xml`,
  `/wp-sitemap.xml`. Sitemap-indexen recursief volgen (max 10 child-sitemaps, max 2000 URL's totaal).
  Elke opgehaalde sitemap → `SitemapInfo` (parse-fouten in `error`, NL).
- BFS vanaf homepage; seeds uit sitemaps krijgen `depth=1`, `discovered_from=None`.
  Zelfde site = `urlutils.same_site` (www/non-www gelijk). Alleen `looks_like_html`-URL's.
  Normaliseer met `normalize_url`; dedupe. Stop bij `config.max_pages` pagina's.
- Links extraheren uit `<a href>`; sla `mailto:`, `tel:`, `javascript:`, fragmenten over.
- Alleen responses met `Content-Type` die `text/html` bevat krijgen `html` gevuld.
- Redirects: `requests` volgt ze; zet `redirect_chain` = `[r.url for r in resp.history]`,
  `final_url` = `resp.url`, `status` = eindstatus. Een redirect naar een externe host:
  pagina opslaan met de redirect-info, niet verder crawlen.
- Netwerkfout → `PageData(status=0, error=http.last_error)`.
- `on_progress(f"[{n}/{max}] {url}")` per opgehaalde pagina.
- Headers opslaan lowercase: `{k.lower(): v for k, v in resp.headers.items()}`.

### `wp_seo_audit/site_type.py`

```python
def detect(pages: list[PageData], base_url: str) -> SiteTypeResult
def profile(site_type: SiteType) -> SiteTypeProfile

@dataclass
class SiteTypeProfile:
    thin_content_words: int              # drempel voor THIN_CONTENT
    expected_schema: dict[str, str]      # schema-type -> NL-uitleg waarom verwacht
    priority_boost: dict[str, Priority]  # finding-code -> prioriteit-override voor dit sitetype
```

Gewogen signaalscores per sitetype (0..1 na normalisatie). Signalen o.a.:
- **webshop**: WooCommerce-classes/paden (`woocommerce`, `/product/`, `/winkel/`, `/shop/`, `/cart/`, `add-to-cart`), Product/Offer-schema, prijzen (`€`, `data-price`), "winkelmand"/"bestellen".
- **lokaal-bedrijf**: LocalBusiness-schema, NL-adres/postcode-patroon (`\b\d{4}\s?[A-Z]{2}\b`), telefoonnummer, "openingstijden", Google Maps-embed.
- **blog**: Article-schema, `/blog/`, datums in URL's/`<time>`, auteursvermeldingen, reacties.
- **nieuws**: NewsArticle-schema, hoge publicatiefrequentie (veel `<time>` recent), categorieën/dossiers.
- **saas**: "pricing"/"tarieven"/"abonnement", "login"/"inloggen" + "aanmelden", "features"/"functies", "gratis proberen", "API", "demo".
- **lead-generatie**: formulieren (>1 `<form>` buiten zoekveld), "offerte", "vrijblijvend", "contact opnemen", "terugbelverzoek", diensten-pagina's.
- **portfolio**: "portfolio"/"projecten"/"werk"/"cases", galerijen (veel `<img>` weinig tekst).

`confidence` = topscore; bij topscore < 0.35 → GENERIC. `signals` bevat NL-omschrijvingen
van wat er gevonden is ("WooCommerce gedetecteerd", "12 pagina's met prijzen", ...).
Profielen: webshop `thin_content_words=80`, nieuws/blog `250`, overig `150`.
`priority_boost`-voorbeelden: webshop → `SCHEMA_TYPE_EXPECTED: P1`; lokaal-bedrijf →
`SCHEMA_TYPE_EXPECTED: P1`; nieuws → `TITLE_DUPLICATE: P0`.

### Check-modules (`wp_seo_audit/checks/*.py`)

Elke module: één klasse `XxxChecks(Check)` met `name` (NL), `category`, `run(ctx) -> list[Finding]`.
Impact/effort: geef realistische waarden (impact 5 = indexatie-blokkerend; effort 1 = één klik/veldje).
**Alleen deze modules leveren `FixTarget`s** (met `current` gevuld en `proposed` leeg — de
suggestie-laag vult `proposed` later): onpage (SEO_TITLE, SEO_DESCRIPTION), images (ALT_TEXT).
`FixTarget.url` = `page.final_url` (dat is de canonieke live-URL).

#### `technical.py` — `TechnicalChecks`, category `techniek`, name "Technische basis"

| code | prio | wat |
|---|---|---|
| HTTPS_MISSING | P0 | base_url is http:// of https-variant faalt |
| HTTP_NOT_REDIRECTED | P1 | `http://host/` geeft 200 i.p.v. redirect naar https (extra request) |
| MIXED_CONTENT | P1 | `http://`-src/href voor img/script/link/iframe op https-pagina's |
| WWW_INCONSISTENT | P2 | zowel www- als non-www-variant van homepage geeft 200 zonder redirect (extra request naar de andere variant) |
| NOINDEX_PAGE | P0 | meta robots/X-Robots-Tag met noindex op gecrawlde pagina's; homepage-noindex expliciet benoemen |
| ROBOTS_BLOCKS_ALL | P0 | robots.txt met `Disallow: /` voor `*` |
| ROBOTS_MISSING | P3 | geen robots.txt (status 404/0) |
| SITEMAP_MISSING | P1 | geen enkele sitemap gevonden |
| SITEMAP_ERROR | P1 | sitemap aanwezig maar niet parsebaar / verkeerde status |
| SITEMAP_NOT_IN_ROBOTS | P3 | sitemap bestaat maar geen `Sitemap:`-regel in robots.txt |
| SITEMAP_BROKEN_URLS | P2 | sample (max 25) sitemap-URL's die niet in de crawl zitten HEAD'en; 4xx/5xx/redirects rapporteren |
| CANONICAL_MISSING | P2 | pagina's zonder `<link rel=canonical>` |
| CANONICAL_MISMATCH | P1 | canonical wijst naar andere URL dan `final_url` (na normalize; www/trailing-slash-verschil telt) |
| CANONICAL_MULTIPLE | P1 | >1 canonical-tag |
| VIEWPORT_MISSING | P1 | geen `<meta name=viewport>` |
| LANG_ATTR_MISSING | P2 | `<html>` zonder `lang` |
| CHARSET_MISSING | P3 | geen `<meta charset>` / http-equiv |
| FAVICON_MISSING | P3 | geen icon-link én `/favicon.ico` niet 200 (extra HEAD, cache via resource_status) |
| CUSTOM_404_MISSING | P2 | GET `base_url + "/wp-seo-audit-bestaat-niet-<vast>"`: status 200 = soft-404 (P1-tekst), status ≠404 benoemen |
| REDIRECT_CHAIN | P2 | gecrawlde URL's met ≥2 redirects in de keten |
| HREFLANG_INVALID | P2 | alleen als hreflang aanwezig: ongeldige taalcodes of ontbrekende x-default bij ≥2 talen |

#### `onpage.py` — `OnPageChecks`, category `on-page`, name "Titels, descriptions en koppen"

Title = `<title>`-tekst (gestript). Meta description = `meta[name=description]`.
Lengtenormen: title 30–60 tekens (te lang >60 = P2, te kort <30 én <4 woorden = P3, missend = P0).
Description 70–160 (missend = P1, te lang >160 = P3, te kort <70 = P3).

| code | prio | fixable |
|---|---|---|
| TITLE_MISSING | P0 | SEO_TITLE — target per pagina, `current=""` |
| TITLE_TOO_LONG | P2 | SEO_TITLE |
| TITLE_TOO_SHORT | P3 | SEO_TITLE |
| TITLE_DUPLICATE | P1 | SEO_TITLE — alle pagina's van elke dubbelgroep, behalve de eerste |
| META_DESC_MISSING | P1 | SEO_DESCRIPTION |
| META_DESC_TOO_LONG | P3 | SEO_DESCRIPTION |
| META_DESC_TOO_SHORT | P3 | SEO_DESCRIPTION |
| META_DESC_DUPLICATE | P2 | SEO_DESCRIPTION |
| H1_MISSING | P1 | MANUAL |
| H1_MULTIPLE | P2 | MANUAL |
| HEADING_HIERARCHY | P3 | MANUAL — overgeslagen niveaus (h1→h3) |
| URL_UNFRIENDLY | P3 | MANUAL — uppercase, underscores, >100 tekens of ≥3 queryparams in gecrawlde interne URL's |

Voor duplicaat-checks: alleen pagina's met status 200; normaliseer whitespace; case-insensitief.

#### `content.py` — `ContentChecks`, category `content`, name "Content-kwaliteit"

Zichtbare tekst: verwijder `script/style/noscript/template/nav/header/footer/aside` en tel woorden
op basis van `soup.get_text()` van wat overblijft (main/article als aanwezig, anders body).

| code | prio | wat |
|---|---|---|
| THIN_CONTENT | P2 | woorden < profiel-drempel (`site_type.profile`), homepage en duidelijk functionele pagina's (contact, login, cart, checkout, privacy) uitzonderen |
| DUPLICATE_CONTENT | P1 | exact dubbele pagina's: hash van genormaliseerde zichtbare tekst (>200 woorden) |
| PLACEHOLDER_CONTENT | P1 | "lorem ipsum", "hello world"/"hallo wereld", "voorbeeldpagina"/"sample page" in zichtbare tekst |

#### `images.py` — `ImageChecks`, category `afbeeldingen`, name "Afbeeldingen"

`<img>`-tags op alle html_pages. Skip tracking-pixels (width/height ≤ 2, `src` met `pixel`).

| code | prio | wat |
|---|---|---|
| IMG_ALT_MISSING | P2 | imgs zonder alt of alt="" (decoratieve met `role=presentation`/`aria-hidden=true` overslaan). FixType.ALT_TEXT: per unieke afbeelding één target — `url` = pagina, `media_src` = absolute src, `current` = "". Alleen voor afbeeldingen op dezelfde site (incl. subdomeinen met zelfde basisdomein). |
| IMG_BROKEN | P1 | sample (config.image_sample) unieke srcs HEAD'en via resource_status-cache; 4xx/5xx/0 |
| IMG_TOO_LARGE | P2 | content-length > 300 KB in dezelfde sample |
| IMG_OLD_FORMAT | P3 | >50% van de afbeeldingen jpg/png terwijl 0 webp/avif; alleen melden bij ≥10 afbeeldingen |
| IMG_LAZY_MISSING | P3 | pagina's met ≥8 imgs waarvan <25% `loading=lazy` |

#### `links.py` — `LinkChecks`, category `links`, name "Interne en externe links"

Bouw linkgraaf uit alle html_pages (`<a href>` genormaliseerd).

| code | prio | wat |
|---|---|---|
| LINK_BROKEN_INTERNAL | P1 | interne links naar gecrawlde pagina's met 4xx/5xx/0, plus niet-gecrawlde interne targets HEAD'en (max 50, cache) |
| LINK_BROKEN_EXTERNAL | P2 | alleen als config.check_external_links: sample externe links (config.external_link_sample) HEAD'en; 4xx/5xx/0. Let op: sommige sites blokkeren HEAD → status 403/405/999 niet als kapot rapporteren |
| ORPHAN_PAGES | P2 | URL's in sitemap die niet intern gelinkt worden vanaf gecrawlde pagina's (alleen zinvol als er een sitemap is; homepage uitzonderen) |
| DEEP_PAGES | P3 | gecrawlde pagina's met depth ≥ 5 |
| NOFOLLOW_INTERNAL | P3 | interne links met rel=nofollow |
| GENERIC_ANCHORS | P3 | ≥30% interne links met anker "klik hier"/"lees meer"/"hier"/"read more"/"click here" |

#### `schema.py` — `SchemaChecks`, category `structured-data`, name "Structured data"

Parse alle `<script type="application/ld+json">` (JSON met mogelijk arrays/@graph — beide vormen
ondersteunen; verzamel alle `@type`-waarden per pagina, ook genest in @graph).

| code | prio | wat |
|---|---|---|
| SCHEMA_JSON_INVALID | P1 | JSON-LD die niet parsebaar is |
| SCHEMA_MISSING | P2 | site heeft nergens JSON-LD |
| SCHEMA_TYPE_EXPECTED | P2* | verwachte types uit `site_type.profile(...).expected_schema` ontbreken sitewide (bijv. webshop zonder Product op productpagina's — productpagina = URL met `/product`/`/shop`/`/winkel` of Offer-signalen). *prioriteit via profile.priority_boost |
| SCHEMA_BREADCRUMBS_MISSING | P3 | geen BreadcrumbList terwijl site >20 pagina's en dieptes ≥3 heeft |
| SCHEMA_LOCALBUSINESS_INCOMPLETE | P1 | alleen lokaal-bedrijf: LocalBusiness aanwezig maar zonder address/telephone/openingHours |

#### `social.py` — `SocialChecks`, category `social`, name "Social sharing"

| code | prio | wat |
|---|---|---|
| OG_MISSING | P2 | pagina's zonder og:title/og:description/og:image (alle drie weg) |
| OG_IMAGE_MISSING | P2 | og:title aanwezig maar og:image ontbreekt |
| TWITTER_CARD_MISSING | P3 | geen twitter:card terwijl OG wel aanwezig |

#### `performance.py` — `PerformanceChecks`, category `performance`, name "Performance-indicatoren"

Lichtgewicht indicatoren (geen echte Core Web Vitals — dat in de beschrijving vermelden).

| code | prio | wat |
|---|---|---|
| SLOW_RESPONSE | P1 | mediaan fetch_time_ms > 1500 óf ≥25% van de pagina's > 2500ms |
| COMPRESSION_MISSING | P2 | geen `content-encoding: gzip/br/zstd` op HTML-responses |
| HTML_TOO_LARGE | P3 | pagina's met size_bytes > 300 KB |
| TOO_MANY_ASSETS | P3 | pagina's met >30 `<script src>` of >15 externe stylesheets |
| CACHE_HEADERS_MISSING | P3 | HTML zonder cache-control is normaal — check alleen dat er ETag/Last-Modified aanwezig is op HTML; anders P3-melding |

#### `wordpress.py` — `WordPressChecks`, category `wordpress`, name "WordPress-specifiek"

Gebruikt `ctx.wp` (al gevuld door `wp_detect`). Geen findings als `ctx.wp.is_wordpress` False —
behalve niets: dan gewoon lege lijst.

| code | prio | wat |
|---|---|---|
| WP_NO_SEO_PLUGIN | P1 | WordPress zonder herkende SEO-plugin — uitleggen dat automatische title/description-fixes dan niet kunnen |
| WP_REST_UNAVAILABLE | P2 | REST API niet bereikbaar → automatische fixes onmogelijk; uitleggen |
| WP_VERSION_LEAK | P3 | generator-meta lekt WP-versie |
| WP_XMLRPC_OPEN | P2 | xmlrpc.php bereikbaar (POST-probe status <400 of bekende fault-response) — security |
| WP_USER_ENUM | P2 | /wp-json/wp/v2/users publiek → gebruikersnamen lekken — security/privacy |

### `wp_seo_audit/wp_detect.py`

```python
def detect_wordpress(base_url: str, pages: list[PageData], http: HttpClient) -> WPInfo
```
- HTML-signalen: `/wp-content/`/`/wp-includes/` in asset-URL's, generator-meta
  (`WordPress x.y`), Yoast-comment (`<!-- This site is optimized with the Yoast`),
  RankMath-comment (`Rank Math`), AIOSEO-comment (`All in One SEO`), SEOPress-comment,
  themanaam uit `/wp-content/themes/<naam>/`, WooCommerce-classes (`woocommerce`).
- REST-probe: GET `base_url + "/wp-json/"` → 200 met JSON en veld `namespaces` ⇒
  `rest_available=True`, `rest_url` (uit het antwoordveld `url`? nee: gewoon base+/wp-json/).
  Als /wp-json/ faalt: probeer `<link rel="https://api.w.org/">` uit de homepage-HTML.
- `users_endpoint_open`: GET `<rest>/wp/v2/users` → 200 met niet-lege lijst.
- `xmlrpc_open`: POST `base_url + "/xmlrpc.php"` met body `<?xml ...` demo.sayHello →
  status 200 met `methodResponse` in body.
- Alles fail-safe: netwerkfouten ⇒ velden blijven default.

## Suggestie-laag

`suggest.py` (heuristisch, geen AI) vult `FixTarget.proposed` voor targets waar `proposed == ""`:
- SEO_TITLE: bestaande title inkorten op woordgrens ≤60 (te lang), of `<h1>`-tekst + " | <sitenaam>" (missend/te kort). Sitenaam = og:site_name of `<title>` van homepage na de scheider.
- SEO_DESCRIPTION: eerste zinnen zichtbare tekst tot ~155 tekens op woordgrens, zonder afbreken midden in een zin waar mogelijk.
- ALT_TEXT: van bestandsnaam → woorden (`-`/`_` → spatie, extensie eraf, cijferreeksen/maten zoals `300x200` en `scaled` eruit), gecapitaliseerd. Als resultaat < 3 tekens of alleen cijfers: target laten vervallen (geen zinnige suggestie).
Elke suggestie krijgt `note` met herkomst, bijv. "Voorstel op basis van de eerste alinea; controleer voor publicatie."

`ai_suggest.py` (optioneel): herschrijft proposals via de Claude API als `--ai-suggest` én
`ANTHROPIC_API_KEY`. Faalt stil terug op de heuristiek (waarschuwing, geen crash).

## WordPress-schrijfpad

`wp_client.py`: REST-client met Application Passwords (basic auth).
- SEO-meta per plugin: Yoast `_yoast_wpseo_title`/`_yoast_wpseo_metadesc`; RankMath
  `rank_math_title`/`rank_math_description`; SEOPress `_seopress_titles_title`/`_seopress_titles_desc`.
  Deze protected meta is **niet** standaard via REST schrijfbaar ⇒ bridge-plugin vereist
  (registreert ze met `show_in_rest` + `auth_callback`). AIOSEO gebruikt eigen tabellen ⇒ geen
  automatische fix; fixer meldt dit eerlijk.
- alt-tekst: native `POST /wp/v2/media/<id>` met `{"alt_text": ...}`.
- URL→object-resolutie: `/wp/v2/types` → alle rest_bases; per base `?slug=<laatste pad-segment>`
  proberen op posts, pages en CPT's; match op genormaliseerde `link`. Fallback `/wp/v2/search`.
- Media-resolutie: `/wp/v2/media?search=<bestandsnaam zonder maat-suffix>`; match op
  `source_url` waarbij WordPress-maatsuffix (`-300x200`) en `-scaled` genegeerd worden.

`fixer.py`: leest plan-JSON, groepeert uitvoerbare fixes, en:
1. verifieert verbinding + bridge (`GET <rest>/wp-seo-audit/v1/ping` voor meta-fixes),
2. haalt per target de **actuele** waarde op; wijkt die af van `current` in het plan ⇒ waarschuwen,
3. toont diff (huidig → voorgesteld) en vraagt per fix `[j]a / [n]ee / [a]lles / [b]ewerk / [s]top`,
4. schrijft, verifieert door opnieuw op te halen, logt naar `rollback-<timestamp>.json`,
5. niets uitvoeren zonder expliciete bevestiging; `--dry-run` toont alleen; `--yes-all` bevestigt alles vooraf.

## Rapport

`report.py`:
- Terminal: kop met site + sitetype + WP-detectie; samenvatting per prioriteit; tabel top-bevindingen; pad naar bestanden.
- Markdown: volledig rapport — managementsamenvatting, quick wins (impact ≥4, effort ≤2), alle bevindingen per prioriteit met URL-voorbeelden (max 10 per bevinding, met "en nog N andere"), bijlage crawl-statistieken.
- JSON-plan via `models.plan_to_json`.
