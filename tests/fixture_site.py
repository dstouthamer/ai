"""Een lokale fixture-website met bewust ingebouwde SEO-problemen.

Wordt door de end-to-end test geserveerd op http://127.0.0.1:<port>/. De pagina's
bevatten een mix van correcte en foute SEO-elementen, zodat we kunnen controleren
dat de checks precies de juiste bevindingen produceren (en geen valse).

Bewust ingebouwde problemen (met de finding-code die we verwachten):
- home: prima titel, wél canonical/viewport/og — dient als 'schone' referentie
- /over-ons: meta description ontbreekt (META_DESC_MISSING), H1 ontbreekt (H1_MISSING)
- /diensten: title te lang >60 (TITLE_TOO_LONG), 2× H1 (H1_MULTIPLE)
- /product/blauwe-widget: afbeelding zonder alt (IMG_ALT_MISSING), geen Product-schema
- /product/rode-widget: idem, dubbele title met blauwe-widget (TITLE_DUPLICATE)
- /contact: dun (THIN_CONTENT is uitgezonderd voor contact — dus GEEN finding), noindex? nee
- /blog/oud-bericht: placeholder 'lorem ipsum' (PLACEHOLDER_CONTENT)
- /verborgen: meta robots noindex (NOINDEX_PAGE)
- /kapot-doel: bestaat niet → interne link ernaartoe is kapot (LINK_BROKEN_INTERNAL)
- sitemap.xml verwijst naar /wees-pagina die nergens gelinkt is (ORPHAN_PAGES)
"""
from __future__ import annotations

SITE_NAME = "Widgetwinkel"

# Elke waarde is (content_type, body). Sleutel = pad zoals opgevraagd.
PAGES: dict[str, tuple[str, str]] = {}


def _html(title_tag: str, head_extra: str, body: str, lang: str = ' lang="nl"') -> str:
    return f"""<!DOCTYPE html>
<html{lang}>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{title_tag}
{head_extra}
</head>
<body>
<header><nav><a href="/">Home</a> <a href="/over-ons">Over ons</a> <a href="/diensten">Diensten</a>
<a href="/product/blauwe-widget">Blauwe widget</a> <a href="/product/rode-widget">Rode widget</a>
<a href="/contact">Contact</a> <a href="/blog/oud-bericht">Blog</a> <a href="/verborgen-link">Intern</a></nav></header>
<main>
{body}
</main>
<footer><p>&copy; 2026 Widgetwinkel. <a href="/kapot-doel">Kapotte link</a></p></footer>
</body>
</html>"""


def _canonical(path: str) -> str:
    return f'<link rel="canonical" href="http://SITEHOST{path}">'


def _og(title: str, desc: str = "Beschrijving", img: bool = True) -> str:
    tags = [
        f'<meta property="og:title" content="{title}">',
        f'<meta property="og:description" content="{desc}">',
        '<meta property="og:site_name" content="Widgetwinkel">',
    ]
    if img:
        tags.append('<meta property="og:image" content="http://SITEHOST/img/logo.png">')
    return "\n".join(tags)


# --- homepage: schoon referentiepunt ---
PAGES["/"] = (
    "text/html",
    _html(
        "<title>Widgetwinkel — de beste widgets van Nederland</title>",
        _canonical("/")
        + "\n"
        + '<meta name="description" content="Bij Widgetwinkel koop je de mooiste widgets. Snelle levering, scherpe prijzen en persoonlijk advies voor elke klus.">'
        + "\n"
        + _og("Widgetwinkel")
        + "\n"
        + '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Organization","name":"Widgetwinkel"}</script>',
        """<h1>Welkom bij Widgetwinkel</h1>
<p>Wij verkopen widgets in alle soorten en maten. Onze winkel bestaat al vijftien jaar en
we helpen particulieren en bedrijven aan de juiste widget voor elke toepassing. Bekijk ons
assortiment, lees de reviews van andere klanten en bestel eenvoudig online met levering
binnen één werkdag. Twijfel je welke widget je nodig hebt? Ons team staat klaar met advies.
We hebben blauwe widgets, rode widgets en nog veel meer in het assortiment.</p>
<p>Met meer dan duizend tevreden klanten per maand zijn wij de grootste widgetleverancier
van de regio. Kwaliteit, service en snelheid staan bij ons voorop.</p>
<img src="/img/winkel.jpg" alt="Onze winkel van binnen">""",
    ),
)

# --- over-ons: description mist, H1 mist ---
PAGES["/over-ons"] = (
    "text/html",
    _html(
        "<title>Over ons</title>",
        _canonical("/over-ons") + "\n" + _og("Over ons", img=True),
        """<h2>Ons verhaal</h2>
<p>Widgetwinkel is opgericht in 2011 door twee widget-liefhebbers. Sindsdien zijn we
uitgegroeid tot een team van twintig mensen die dagelijks werken aan de beste
widget-ervaring. We geloven in eerlijke producten, goede service en tevreden klanten.
Onze missie is om iedereen aan de juiste widget te helpen, of je nu thuis klust of een
groot project leidt. Duurzaamheid en kwaliteit staan centraal in alles wat we doen.</p>""",
    ),
)

# --- diensten: title te lang, dubbele H1 ---
PAGES["/diensten"] = (
    "text/html",
    _html(
        "<title>Onze uitgebreide diensten voor widgets, installatie, onderhoud, reparatie en advies op maat</title>",
        _canonical("/diensten")
        + "\n"
        + '<meta name="description" content="Van installatie tot onderhoud: ontdek alle diensten die Widgetwinkel biedt voor jouw widgets, groot en klein.">'
        + "\n"
        + _og("Diensten"),
        """<h1>Onze diensten</h1>
<h1>Wat wij voor je doen</h1>
<p>Wij bieden installatie, onderhoud en reparatie van alle widgets. Ook geven we advies op
maat en verzorgen we trainingen voor bedrijven. Ons ervaren team komt door heel Nederland
langs om jouw widgets werkend te krijgen en te houden. Neem contact op voor de mogelijkheden
en een vrijblijvende offerte voor jouw specifieke situatie en wensen.</p>""",
    ),
)

# --- product blauw: img zonder alt, geen Product-schema ---
PAGES["/product/blauwe-widget"] = (
    "text/html",
    _html(
        "<title>Blauwe widget kopen | Widgetwinkel</title>",
        _canonical("/product/blauwe-widget")
        + "\n"
        + '<meta name="description" content="Koop de blauwe widget online bij Widgetwinkel. Sterk, stijlvol en snel geleverd. Nu met gratis verzending vanaf 50 euro.">'
        + "\n"
        + _og("Blauwe widget"),
        """<h1>Blauwe widget</h1>
<img src="/img/blauwe-widget-800x600.jpg">
<p>De blauwe widget is ons populairste product. Gemaakt van hoogwaardig materiaal, gaat hij
jaren mee. Ideaal voor zowel thuisgebruik als professionele toepassingen. Prijs: € 29,95.
Op voorraad en vandaag besteld is morgen in huis. Bekijk ook de rode variant.</p>
<p>Specificaties: kleur blauw, gewicht 200 gram, garantie twee jaar. Duizenden klanten
gingen je voor. Bestel nu en ervaar zelf waarom dit onze bestseller is.</p>""",
    ),
)

# --- product rood: img zonder alt, DUBBELE title met blauw ---
PAGES["/product/rode-widget"] = (
    "text/html",
    _html(
        "<title>Blauwe widget kopen | Widgetwinkel</title>",  # bewust identiek → TITLE_DUPLICATE
        _canonical("/product/rode-widget")
        + "\n"
        + '<meta name="description" content="Koop de rode widget online bij Widgetwinkel. Sterk, stijlvol en snel geleverd. Nu met gratis verzending vanaf 50 euro.">'
        + "\n"
        + _og("Rode widget"),
        """<h1>Rode widget</h1>
<img src="/img/rode-widget-800x600.jpg">
<p>De rode widget is de opvallende variant voor wie iets extra's zoekt. Zelfde kwaliteit als
de blauwe, maar dan in vurig rood. Prijs: € 32,95. Gemaakt om te presteren en op te vallen.
Op voorraad en snel geleverd door heel Nederland. Een echte aanrader.</p>
<p>Specificaties: kleur rood, gewicht 210 gram, garantie twee jaar. Combineer met de blauwe
widget voor het complete setje.</p>""",
    ),
)

# --- contact: kort (functioneel → geen thin-content-finding verwacht) ---
PAGES["/contact"] = (
    "text/html",
    _html(
        "<title>Contact | Widgetwinkel</title>",
        _canonical("/contact")
        + "\n"
        + '<meta name="description" content="Neem contact op met Widgetwinkel. Bel, mail of kom langs in onze winkel. We helpen je graag verder.">'
        + "\n"
        + _og("Contact"),
        """<h1>Contact</h1>
<p>Bel ons op 020-1234567 of mail naar info@widgetwinkel.nl. Adres: Widgetstraat 1, 1000 AA
Amsterdam. Geopend op werkdagen.</p>
<form><input name="naam"><input name="email"><button>Versturen</button></form>""",
    ),
)

# --- blog: placeholder-tekst ---
PAGES["/blog/oud-bericht"] = (
    "text/html",
    _html(
        "<title>Een oud blogbericht over widgets en meer nieuws | Widgetwinkel</title>",
        _canonical("/blog/oud-bericht")
        + "\n"
        + '<meta name="description" content="Lees ons oude blogbericht over widgets. Tips, nieuws en achtergronden uit de wereld van de widget.">'
        + "\n"
        + _og("Oud bericht"),
        """<h1>Oud blogbericht</h1>
<p>Lorem ipsum dolor sit amet, consectetur adipiscing elit. Sed do eiusmod tempor incididunt
ut labore et dolore magna aliqua. Ut enim ad minim veniam, quis nostrud exercitation ullamco
laboris nisi ut aliquip ex ea commodo consequat. Duis aute irure dolor in reprehenderit in
voluptate velit esse cillum dolore eu fugiat nulla pariatur excepteur sint occaecat.</p>""",
    ),
)

# --- verborgen: noindex ---
PAGES["/verborgen"] = (
    "text/html",
    _html(
        "<title>Verborgen pagina | Widgetwinkel</title>",
        _canonical("/verborgen")
        + "\n"
        + '<meta name="robots" content="noindex, nofollow">'
        + "\n"
        + '<meta name="description" content="Deze pagina hoort niet in de zoekresultaten te staan en is alleen voor intern gebruik bedoeld.">',
        """<h1>Verborgen</h1>
<p>Deze pagina is bewust op noindex gezet. Hij is alleen bereikbaar via een directe link en
hoort niet geïndexeerd te worden door zoekmachines. Hier staat interne informatie voor
medewerkers over lopende zaken en processen binnen het bedrijf.</p>""",
    ),
)

# Pagina die vanaf verborgen wordt gelinkt, zodat verborgen in de crawl komt.
PAGES["/verborgen-link"] = (
    "text/html",
    _html(
        "<title>Naar verborgen | Widgetwinkel</title>",
        _canonical("/verborgen-link")
        + "\n"
        + '<meta name="description" content="Interne doorverwijspagina naar afgeschermde informatie voor medewerkers van Widgetwinkel intern.">',
        '<h1>Doorverwijzing</h1><p>Ga naar de <a href="/verborgen">verborgen pagina</a> voor '
        "interne informatie. Deze pagina dient enkel als tussenstap en bevat verder geen "
        "publieke inhoud van belang voor bezoekers van de website.</p>",
    ),
)


ROBOTS_TXT = """User-agent: *
Allow: /
Disallow: /wp-admin/

Sitemap: http://SITEHOST/sitemap.xml
"""

SITEMAP_XML = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>http://SITEHOST/</loc></url>
<url><loc>http://SITEHOST/over-ons</loc></url>
<url><loc>http://SITEHOST/diensten</loc></url>
<url><loc>http://SITEHOST/product/blauwe-widget</loc></url>
<url><loc>http://SITEHOST/product/rode-widget</loc></url>
<url><loc>http://SITEHOST/contact</loc></url>
<url><loc>http://SITEHOST/blog/oud-bericht</loc></url>
<url><loc>http://SITEHOST/wees-pagina</loc></url>
</urlset>
"""

# Wees-pagina bestaat wel (200) maar wordt nergens intern gelinkt → ORPHAN_PAGES.
PAGES["/wees-pagina"] = (
    "text/html",
    _html(
        "<title>Weespagina | Widgetwinkel</title>",
        _canonical("/wees-pagina")
        + "\n"
        + '<meta name="description" content="Deze pagina staat wel in de sitemap maar wordt nergens intern gelinkt, een klassieke weespagina.">',
        "<h1>Weespagina</h1><p>Deze pagina is alleen via de sitemap te vinden en wordt door "
        "geen enkele andere pagina op de site gelinkt. Daardoor is hij lastig vindbaar voor "
        "zowel bezoekers als zoekmachines, wat we met deze fixture willen aantonen in de test.</p>",
    ),
)
