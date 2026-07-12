"""Sitetype-detectie op basis van gewogen signalen.

`detect()` bekijkt de zichtbare HTML/tekst en de URL-paden van alle succesvol
opgehaalde pagina's (status 200) en berekent per kandidaat-sitetype een
gewogen score (0..1). Het type met de hoogste score wordt gekozen; blijft die
onder 0.35, dan is het resultaat `SiteType.GENERIC` (de scores blijven wel
ingevuld zodat het rapport de afweging kan tonen).

`profile()` geeft per sitetype de audit-parameters terug: de drempel voor
'dunne' content, welke schema-typen verwacht worden en welke finding-codes een
zwaardere prioriteit krijgen voor dit type site.

Deze module mag de audit nooit laten crashen: per pagina en per signaal worden
parsefouten netjes afgevangen.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from .models import PageData, Priority, SiteType, SiteTypeResult

# Drempel waaronder we geen type met vertrouwen durven te kiezen.
_CONFIDENCE_THRESHOLD = 0.35

# Kandidaat-typen waarop we scoren (GENERIC is de val-terug, geen kandidaat).
_CANDIDATES: list[SiteType] = [
    SiteType.WEBSHOP,
    SiteType.LOCAL,
    SiteType.BLOG,
    SiteType.NEWS,
    SiteType.SAAS,
    SiteType.LEADGEN,
    SiteType.PORTFOLIO,
]

# Nederlandse postcode: vier cijfers, optionele spatie, twee hoofdletters.
_POSTCODE_RE = re.compile(r"\b\d{4}\s?[A-Z]{2}\b")
# Grove Nederlandse telefoonnummer-herkenning (0... of +31...).
_PHONE_RE = re.compile(r"(?:\+31|0)[\s\-]?\d(?:[\s\-]?\d){6,9}")
# Jaartal in het URL-pad, bijv. /2023/ (typisch voor blog/nieuws-permalinks).
_YEAR_URL_RE = re.compile(r"/(?:19|20)\d{2}/")
# 'api' als los woord (niet 'therapie', 'capaciteit', ...).
_API_RE = re.compile(r"\bapi\b")

# Schema.org-typen die als 'lokaal bedrijf' tellen (LocalBusiness + subtypes).
_LOCAL_SCHEMA_TYPES = {
    "localbusiness", "restaurant", "store", "dentist", "hairsalon", "autorepair",
    "plumber", "electrician", "lawyer", "attorney", "medicalclinic", "physician",
    "cafe", "bar", "bakery", "realestateagent", "lodgingbusiness",
    "professionalservice", "homeandconstructionbusiness", "automotivebusiness",
    "healthandbeautybusiness", "foodestablishment", "medicalbusiness",
    "legalservice", "travelagency", "insuranceagency", "accountingservice",
}


@dataclass
class SiteTypeProfile:
    """Audit-parameters die van het sitetype afhangen."""

    thin_content_words: int                       # drempel voor THIN_CONTENT
    expected_schema: dict[str, str] = field(default_factory=dict)      # schema-type -> NL-uitleg
    priority_boost: dict[str, Priority] = field(default_factory=dict)  # finding-code -> prioriteit-override


@dataclass
class _PageFeat:
    """Voor detectie afgeleide kenmerken van één pagina (status 200)."""

    path: str                 # URL-pad, lowercase
    html_lower: str           # ruwe HTML, lowercase (voor class-/attribuut-signalen)
    text_lower: str           # zichtbare tekst, lowercase (voor woord-/frasesignalen)
    text_raw: str             # zichtbare tekst met originele casing (voor postcode-regex)
    words: int                # aantal woorden zichtbare tekst
    imgs: int                 # aantal <img>-tags
    forms: int                # aantal formulieren dat geen zoekveld is
    times: int                # aantal <time>-tags
    schema: set[str]          # verzamelde @type-waarden uit JSON-LD, lowercase


@dataclass(frozen=True)
class _Signal:
    """Eén gewogen signaal voor een sitetype.

    `test` geeft True als het signaal op een pagina aanwezig is; `sat_frac` is de
    fractie pagina's waarbij het signaal als volledig aanwezig telt (verzadiging);
    `describe(count)` levert de Nederlandse omschrijving voor het rapport.
    """

    weight: float
    sat_frac: float
    test: Callable[[_PageFeat], bool]
    describe: Callable[[int], str]


def _n(count: int) -> str:
    """Formatteer een pagina-aantal netjes in het Nederlands."""
    return "1 pagina" if count == 1 else f"{count} pagina's"


def _has_local_schema(schema: set[str]) -> bool:
    """True als er een LocalBusiness-(sub)type in de schema-typen zit."""
    for t in schema:
        if "localbusiness" in t or t in _LOCAL_SCHEMA_TYPES:
            return True
    return False


def _collect_schema_types(node: Any, out: set[str]) -> None:
    """Verzamel recursief alle @type-waarden (ook genest in @graph/arrays)."""
    if isinstance(node, dict):
        t = node.get("@type")
        if isinstance(t, str):
            out.add(t.lower())
        elif isinstance(t, list):
            for x in t:
                if isinstance(x, str):
                    out.add(x.lower())
        for v in node.values():
            _collect_schema_types(v, out)
    elif isinstance(node, list):
        for x in node:
            _collect_schema_types(x, out)


def _count_content_forms(soup: BeautifulSoup) -> int:
    """Tel formulieren die geen (enkel) zoekveld zijn."""
    n = 0
    for form in soup.find_all("form"):
        blob = " ".join(
            [
                " ".join(form.get("class") or []),
                str(form.get("action") or ""),
                str(form.get("role") or ""),
                str(form.get("id") or ""),
            ]
        ).lower()
        if "search" in blob or "zoek" in blob:
            continue
        inputs = form.find_all("input")
        types = {(i.get("type") or "text").lower() for i in inputs}
        # Formulier met alleen een zoekveld (evt. plus hidden/submit) overslaan.
        if "search" in types and types <= {"search", "hidden", "submit"}:
            continue
        n += 1
    return n


def _extract_features(page: PageData) -> _PageFeat:
    """Leid de detectie-kenmerken van één pagina af (fail-safe)."""
    path = urlsplit(page.final_url or page.url).path.lower()
    html_lower = ""
    text_lower = ""
    text_raw = ""
    words = 0
    imgs = 0
    forms = 0
    times = 0
    schema: set[str] = set()

    if page.html:
        html_lower = page.html.lower()
        try:
            # Eigen parse (niet de gecachete page.soup) zodat we hem straks
            # veilig kunnen strippen zonder andere checks te beïnvloeden.
            soup = BeautifulSoup(page.html, "lxml")
        except Exception:
            soup = None
        if soup is not None:
            # JSON-LD verzamelen vóór we scripts weghalen.
            for tag in soup.find_all("script"):
                if "ld+json" not in (tag.get("type") or "").lower():
                    continue
                raw = tag.string
                if raw is None:
                    raw = tag.get_text()
                if not raw or not raw.strip():
                    continue
                try:
                    _collect_schema_types(json.loads(raw), schema)
                except Exception:
                    continue
            imgs = len(soup.find_all("img"))
            times = len(soup.find_all("time"))
            try:
                forms = _count_content_forms(soup)
            except Exception:
                forms = 0
            for tag in soup.find_all(["script", "style", "noscript", "template"]):
                tag.decompose()
            text_raw = soup.get_text(" ", strip=True)
            text_lower = text_raw.lower()
            words = len(text_raw.split())

    return _PageFeat(path, html_lower, text_lower, text_raw, words, imgs, forms, times, schema)


# --- Gewogen signalen per sitetype -----------------------------------------

_SIGNALS: dict[SiteType, list[_Signal]] = {
    SiteType.WEBSHOP: [
        _Signal(3.0, 0.25,
                lambda f: any(s in f.html_lower for s in ("woocommerce", "add-to-cart", "add_to_cart", "wc-block")),
                lambda n: f"WooCommerce gedetecteerd op {_n(n)}"),
        _Signal(2.0, 0.15,
                lambda f: any(s in f.path for s in ("/product", "/producten", "/winkel", "/shop", "/cart",
                                                    "/checkout", "/afrekenen", "/winkelmand", "/kassa")),
                lambda n: f"Webshop-URL's (product/winkel/kassa) op {_n(n)}"),
        _Signal(2.5, 0.15,
                lambda f: bool(f.schema & {"product", "offer", "aggregateoffer"}),
                lambda n: f"Product/Offer-schema gevonden op {_n(n)}"),
        _Signal(1.5, 0.30,
                lambda f: ("€" in f.text_raw) or ("data-price" in f.html_lower)
                or ("woocommerce-price" in f.html_lower),
                lambda n: f"Prijzen (€) aangetroffen op {_n(n)}"),
        _Signal(1.5, 0.20,
                lambda f: any(s in f.text_lower for s in ("winkelmand", "in winkelwagen",
                                                          "toevoegen aan winkelwagen", "bestellen", "add to cart")),
                lambda n: f"Verkoopteksten (winkelmand/bestellen) op {_n(n)}"),
    ],
    SiteType.LOCAL: [
        _Signal(3.0, 0.10,
                lambda f: _has_local_schema(f.schema),
                lambda n: f"LocalBusiness-schema gevonden op {_n(n)}"),
        _Signal(2.5, 0.15,
                lambda f: bool(_POSTCODE_RE.search(f.text_raw)),
                lambda n: f"Nederlands adres/postcode herkend op {_n(n)}"),
        _Signal(1.5, 0.25,
                lambda f: ("tel:" in f.html_lower) or bool(_PHONE_RE.search(f.text_raw)),
                lambda n: f"Telefoonnummer gevonden op {_n(n)}"),
        _Signal(1.5, 0.15,
                lambda f: any(s in f.text_lower for s in ("openingstijden", "openingstijd",
                                                          "geopend op", "ma t/m", "maandag t/m")),
                lambda n: f"Openingstijden vermeld op {_n(n)}"),
        _Signal(1.5, 0.10,
                lambda f: any(s in f.html_lower for s in ("maps.google", "google.com/maps",
                                                          "maps.googleapis", "/maps/embed", "goo.gl/maps")),
                lambda n: f"Google Maps-embed op {_n(n)}"),
    ],
    SiteType.BLOG: [
        _Signal(2.5, 0.20,
                lambda f: bool(f.schema & {"article", "blogposting", "techarticle"}),
                lambda n: f"Article-schema gevonden op {_n(n)}"),
        _Signal(2.0, 0.20,
                lambda f: any(s in f.path for s in ("/blog", "/category/", "/tag/", "/author/")),
                lambda n: f"Blog-URL's (/blog, /categorie, /tag) op {_n(n)}"),
        _Signal(1.5, 0.30,
                lambda f: (f.times > 0) or bool(_YEAR_URL_RE.search(f.path)),
                lambda n: f"Publicatiedatums (<time>/datum in URL) op {_n(n)}"),
        _Signal(1.5, 0.25,
                lambda f: ("byline" in f.html_lower) or ('rel="author"' in f.html_lower)
                or ("/author/" in f.path)
                or any(s in f.text_lower for s in ("geschreven door", "auteur:", "door de redactie")),
                lambda n: f"Auteursvermeldingen op {_n(n)}"),
        _Signal(1.0, 0.20,
                lambda f: ("comment-form" in f.html_lower) or ("comments-area" in f.html_lower)
                or any(s in f.text_lower for s in ("laat een reactie", "plaats een reactie", "reacties")),
                lambda n: f"Reactiesecties op {_n(n)}"),
    ],
    SiteType.NEWS: [
        _Signal(3.0, 0.15,
                lambda f: bool(f.schema & {"newsarticle", "reportagenewsarticle", "liveblogposting"}),
                lambda n: f"NewsArticle-schema gevonden op {_n(n)}"),
        _Signal(2.0, 0.20,
                lambda f: any(s in f.path for s in ("/nieuws", "/artikel", "/dossier", "/actueel",
                                                    "/binnenland", "/buitenland")),
                lambda n: f"Nieuws-URL's (/nieuws, /dossier) op {_n(n)}"),
        _Signal(1.5, 0.40,
                lambda f: f.times > 0,
                lambda n: f"Veel gedateerde artikelen (<time>) op {_n(n)}"),
        _Signal(1.5, 0.20,
                lambda f: any(s in f.text_lower for s in ("dossier", "rubriek", "redactie",
                                                          "gepubliceerd op", "laatste nieuws")),
                lambda n: f"Nieuwsrubrieken/dossiers benoemd op {_n(n)}"),
    ],
    SiteType.SAAS: [
        _Signal(2.0, 0.15,
                lambda f: ("/pricing" in f.path) or ("/tarieven" in f.path)
                or any(s in f.text_lower for s in ("prijzen", "tarieven", "abonnement", "per maand", "pricing")),
                lambda n: f"Prijs-/abonnementspagina's op {_n(n)}"),
        _Signal(2.0, 0.20,
                lambda f: any(s in f.text_lower for s in ("gratis proberen", "probeer gratis", "start gratis",
                                                          "aanmelden", "registreren", "sign up", "begin gratis")),
                lambda n: f"Aanmeld-/proefoproepen op {_n(n)}"),
        _Signal(1.5, 0.30,
                lambda f: ("inloggen" in f.text_lower) or ("log in" in f.text_lower)
                or any(s in f.path for s in ("/login", "/app", "/dashboard")),
                lambda n: f"Inlog-/app-omgeving op {_n(n)}"),
        _Signal(1.5, 0.20,
                lambda f: bool(_API_RE.search(f.text_lower))
                or any(s in f.text_lower for s in ("features", "functies", "mogelijkheden",
                                                   "integraties", "integrations", "demo aanvragen")),
                lambda n: f"Functies/API/demo genoemd op {_n(n)}"),
    ],
    SiteType.LEADGEN: [
        _Signal(2.5, 0.15,
                lambda f: any(s in f.text_lower for s in ("offerte", "vrijblijvend", "aanvraag", "aanvragen")),
                lambda n: f"Offerte-/aanvraagteksten op {_n(n)}"),
        _Signal(2.0, 0.20,
                lambda f: f.forms >= 1,
                lambda n: f"Contact-/aanvraagformulieren op {_n(n)}"),
        _Signal(2.0, 0.20,
                lambda f: any(s in f.text_lower for s in ("contact opnemen", "neem contact", "terugbelverzoek",
                                                          "bel ons", "gratis adviesgesprek", "afspraak maken",
                                                          "plan een gesprek")),
                lambda n: f"Directe-contactoproepen op {_n(n)}"),
        _Signal(1.5, 0.20,
                lambda f: ("/diensten" in f.path) or ("/services" in f.path)
                or any(s in f.text_lower for s in ("onze diensten", "dienstverlening", "onze aanpak")),
                lambda n: f"Diensten-pagina's op {_n(n)}"),
        _Signal(1.0, 0.15,
                lambda f: any(s in f.text_lower for s in ("gratis offerte", "vrijblijvende offerte",
                                                          "binnen 24 uur", "no cure no pay")),
                lambda n: f"Lead-USP's (gratis offerte, binnen 24 uur) op {_n(n)}"),
    ],
    SiteType.PORTFOLIO: [
        _Signal(2.5, 0.15,
                lambda f: any(s in f.path for s in ("/portfolio", "/cases", "/case", "/projecten",
                                                    "/project", "/werk"))
                or any(s in f.text_lower for s in ("portfolio", "ons werk", "projecten",
                                                   "case study", "recent werk")),
                lambda n: f"Portfolio/cases/werk benoemd op {_n(n)}"),
        _Signal(2.0, 0.25,
                lambda f: f.imgs >= 6 and f.words < 200,
                lambda n: f"Beeldgalerijen (veel afbeeldingen, weinig tekst) op {_n(n)}"),
        _Signal(1.5, 0.15,
                lambda f: bool(f.schema & {"creativework", "imageobject", "imagegallery"}),
                lambda n: f"CreativeWork-/afbeeldingsschema op {_n(n)}"),
        _Signal(1.0, 0.20,
                lambda f: any(s in f.text_lower for s in ("ontwerp", "fotografie", "illustratie",
                                                          "creatief", "vormgeving", "grafisch", "interieur")),
                lambda n: f"Creatieve vakgebieden benoemd op {_n(n)}"),
    ],
}


# --- Profielen (per sitetype) ----------------------------------------------

_EXPECTED_SCHEMA: dict[SiteType, dict[str, str]] = {
    SiteType.WEBSHOP: {
        "Product": "Productpagina's horen Product-schema te bevatten zodat Google prijs, "
                   "voorraad en reviews in de zoekresultaten kan tonen.",
        "Offer": "Offer-schema maakt prijs en beschikbaarheid expliciet voor zoekmachines.",
        "BreadcrumbList": "BreadcrumbList helpt Google de winkelstructuur (categorie > product) "
                          "als kruimelpad in de zoekresultaten te tonen.",
    },
    SiteType.LOCAL: {
        "LocalBusiness": "Een lokaal bedrijf hoort LocalBusiness-schema te hebben met adres, "
                         "telefoonnummer en openingstijden voor lokale zoekresultaten en Google Maps.",
    },
    SiteType.BLOG: {
        "Article": "Blogartikelen horen Article-schema te bevatten (auteur, publicatiedatum) "
                   "voor een rijkere weergave in de zoekresultaten.",
    },
    SiteType.NEWS: {
        "NewsArticle": "Nieuwsartikelen horen NewsArticle-schema te bevatten zodat ze in aanmerking "
                       "komen voor Google Nieuws en de topverhalen-carrousel.",
    },
}

_PRIORITY_BOOST: dict[SiteType, dict[str, Priority]] = {
    SiteType.WEBSHOP: {"SCHEMA_TYPE_EXPECTED": Priority.P1},
    SiteType.LOCAL: {
        "SCHEMA_TYPE_EXPECTED": Priority.P1,
        "SCHEMA_LOCALBUSINESS_INCOMPLETE": Priority.P1,
    },
    # Dubbele titels wegen zwaar voor nieuws (veel vergelijkbare artikelen), maar
    # blokkeren indexatie niet — daarom P1 (hoog), niet P0 (kritiek).
    SiteType.NEWS: {"TITLE_DUPLICATE": Priority.P1},
}


def profile(site_type: SiteType) -> SiteTypeProfile:
    """Geef de audit-parameters (drempels, verwachte schema's, prioriteit-boosts) voor een sitetype."""
    if site_type in (SiteType.WEBSHOP, SiteType.PORTFOLIO):
        # Portfolio-/productpagina's zijn beeld-gedreven en van nature tekstarm;
        # een hoge woorddrempel zou hier valse 'dunne content'-meldingen geven.
        thin = 80
    elif site_type in (SiteType.BLOG, SiteType.NEWS):
        thin = 250
    else:
        thin = 150
    return SiteTypeProfile(
        thin_content_words=thin,
        expected_schema=dict(_EXPECTED_SCHEMA.get(site_type, {})),
        priority_boost=dict(_PRIORITY_BOOST.get(site_type, {})),
    )


def detect(pages: list[PageData], base_url: str) -> SiteTypeResult:
    """Bepaal het sitetype uit de gecrawlde pagina's.

    Werkt op de zichtbare tekst/HTML en URL-paden van alle pagina's met status
    200. Per kandidaat-type worden gewogen signalen geteld en genormaliseerd naar
    een score 0..1. Het hoogst scorende type wint; is die topscore lager dan
    0.35, dan is het resultaat `SiteType.GENERIC` (de scores blijven ingevuld).

    Args:
        pages: alle gecrawlde pagina's (ook fouten/redirects; die worden genegeerd).
        base_url: de genormaliseerde start-URL (wordt momenteel niet gebruikt voor
            de scoring, maar hoort bij het publieke contract).

    Returns:
        Een `SiteTypeResult` met `site_type`, `confidence`, `scores` (per
        kandidaat-type) en `signals` (Nederlandse omschrijvingen van het bewijs).
        `overridden` blijft False; de CLI zet die vlag bij `--site-type`.
    """
    feats: list[_PageFeat] = []
    for page in pages:
        if page.status != 200:
            continue
        try:
            feats.append(_extract_features(page))
        except Exception:
            # Eén onparsebare pagina mag de detectie nooit stoppen.
            continue

    result = SiteTypeResult()
    if not feats:
        return result

    total = len(feats)
    scores: dict[str, float] = {}
    fired: dict[SiteType, list[tuple[float, str]]] = {}

    for site_type in _CANDIDATES:
        signals = _SIGNALS[site_type]
        total_weight = sum(s.weight for s in signals) or 1.0
        accumulated = 0.0
        type_fired: list[tuple[float, str]] = []
        for signal in signals:
            count = 0
            for feat in feats:
                try:
                    if signal.test(feat):
                        count += 1
                except Exception:
                    continue
            if count == 0:
                continue
            frac = count / total
            value = min(1.0, frac / signal.sat_frac)
            contribution = signal.weight * value
            accumulated += contribution
            type_fired.append((contribution, signal.describe(count)))
        scores[site_type.value] = round(accumulated / total_weight, 4)
        fired[site_type] = type_fired

    top_type = max(_CANDIDATES, key=lambda st: scores[st.value])
    top_score = scores[top_type.value]

    result.scores = scores
    result.confidence = top_score
    result.signals = [
        desc for _, desc in sorted(fired[top_type], key=lambda x: x[0], reverse=True)
    ][:8]
    result.site_type = top_type if top_score >= _CONFIDENCE_THRESHOLD else SiteType.GENERIC
    return result
