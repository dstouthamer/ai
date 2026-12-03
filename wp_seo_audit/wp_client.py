"""WordPress REST API-client voor het uitvoeren van fixes.

Authenticatie: WordPress Application Passwords (Basic Auth over HTTPS). Dit is
de aanbevolen, intrekbare manier om namens een gebruiker te schrijven zonder
het echte wachtwoord te delen.

SEO-title/description staan in *protected* postmeta van de SEO-plugin. Die is
standaard niet via de REST API schrijfbaar. De meegeleverde bridge-plugin
(zie `bridge.py`) registreert die metavelden met `show_in_rest` en een
`auth_callback`, plus een ping-endpoint zodat de fixer kan controleren of de
bridge actief is. Alt-tekst op media is wél native schrijfbaar.
"""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import urlsplit

import requests

from .urlutils import normalize_url, strip_www

# Metasleutels per SEO-plugin (title, description).
SEO_META_KEYS = {
    "yoast": ("_yoast_wpseo_title", "_yoast_wpseo_metadesc"),
    "rankmath": ("rank_math_title", "rank_math_description"),
    "seopress": ("_seopress_titles_title", "_seopress_titles_desc"),
}
# AIOSEO bewaart SEO-meta in een eigen tabel, niet in postmeta → geen REST-fix mogelijk.
AIOSEO = "aioseo"


@dataclass
class WPObject:
    """Een opgelost WordPress-object (post/page/CPT of media)."""

    id: int
    rest_base: str          # bijv. "posts", "pages", "product", "media"
    link: str               # publieke URL
    title: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


class WPError(Exception):
    """Nette fout met NL-boodschap voor de gebruiker."""


class WPClient:
    def __init__(
        self,
        base_url: str,
        rest_url: str,
        username: str,
        app_password: str,
        seo_plugin: str = "",
        timeout: float = 20.0,
        verify_tls: bool = True,
    ):
        self.base_url = base_url.rstrip("/")
        self.rest_url = rest_url.rstrip("/") + "/"
        self.username = username
        self.seo_plugin = seo_plugin
        self.timeout = timeout
        self.session = requests.Session()
        self.session.verify = verify_tls
        token = base64.b64encode(f"{username}:{app_password}".encode()).decode()
        self.session.headers.update(
            {
                "Authorization": f"Basic {token}",
                "Accept": "application/json",
                "User-Agent": "wp-seo-audit/1.0 (fixer)",
            }
        )
        self._types_cache: Optional[dict[str, str]] = None   # rest_base -> endpoint
        self._resolve_cache: dict[str, Optional[WPObject]] = {}

    # ---------- lage-niveau helpers ----------

    def _url(self, path: str) -> str:
        return self.rest_url + path.lstrip("/")

    def _request(self, method: str, path: str, **kw) -> requests.Response:
        try:
            resp = self.session.request(method, self._url(path), timeout=self.timeout, **kw)
        except requests.RequestException as e:
            raise WPError(f"Netwerkfout richting WordPress: {e}") from e
        return resp

    def _json(self, resp: requests.Response) -> Any:
        try:
            return resp.json()
        except (ValueError, json.JSONDecodeError):
            snippet = resp.text[:200].replace("\n", " ")
            raise WPError(
                f"Onverwacht (geen-JSON) antwoord van WordPress (HTTP {resp.status_code}): {snippet}"
            )

    # ---------- verbinding & rechten ----------

    def check_connection(self) -> dict[str, Any]:
        """Controleer dat de credentials werken. Geeft het /users/me-object terug."""
        resp = self._request("GET", "wp/v2/users/me", params={"context": "edit"})
        if resp.status_code == 401:
            raise WPError(
                "Authenticatie mislukt (401). Controleer gebruikersnaam en het "
                "Application Password. Application Passwords maak je aan onder "
                "Gebruikers → Profiel → 'Applicatiewachtwoorden'."
            )
        if resp.status_code == 403:
            raise WPError(
                "Geen toestemming (403). De opgegeven gebruiker mag geen inhoud "
                "bewerken. Gebruik een account met de rol Beheerder of Redacteur."
            )
        if resp.status_code != 200:
            raise WPError(f"Onverwachte status bij verbindingscontrole: HTTP {resp.status_code}.")
        me = self._json(resp)
        caps = me.get("capabilities") or {}
        if caps and not (caps.get("edit_posts") or caps.get("edit_pages") or caps.get("manage_options")):
            raise WPError(
                f"Gebruiker '{me.get('name', self.username)}' heeft geen bewerkrechten. "
                "Kies een account met minimaal de rol Redacteur."
            )
        return me

    def bridge_active(self) -> bool:
        """True als de wp-seo-audit-bridge-plugin het ping-endpoint aanbiedt."""
        resp = self._request("GET", "wp-seo-audit/v1/ping")
        if resp.status_code != 200:
            return False
        try:
            data = resp.json()
        except ValueError:
            return False
        return bool(data.get("ok"))

    def bridge_info(self) -> dict[str, Any]:
        """Detail van het ping-endpoint (plugin-versie, gedetecteerde SEO-plugin)."""
        resp = self._request("GET", "wp-seo-audit/v1/ping")
        if resp.status_code == 200:
            try:
                return resp.json()
            except ValueError:
                return {}
        return {}

    # ---------- objectresolutie ----------

    def _load_types(self) -> dict[str, str]:
        """rest_base -> endpoint-pad, voor alle publieke post-typen."""
        if self._types_cache is not None:
            return self._types_cache
        types: dict[str, str] = {}
        resp = self._request("GET", "wp/v2/types", params={"context": "view"})
        if resp.status_code == 200:
            data = self._json(resp)
            for _slug, info in (data.items() if isinstance(data, dict) else []):
                rest_base = info.get("rest_base") or info.get("slug")
                if not rest_base:
                    continue
                # rest_namespace is meestal wp/v2; respecteer een afwijkende namespace.
                ns = info.get("rest_namespace", "wp/v2")
                types[rest_base] = f"{ns}/{rest_base}"
        # Zorg dat de basis-typen altijd aanwezig zijn.
        types.setdefault("posts", "wp/v2/posts")
        types.setdefault("pages", "wp/v2/pages")
        self._types_cache = types
        return types

    def resolve_url(self, url: str) -> Optional[WPObject]:
        """Zoek het WordPress-object achter een publieke URL (post/page/CPT)."""
        key = normalize_url(url)
        if key in self._resolve_cache:
            return self._resolve_cache[key]

        slug = _slug_from_url(url)
        result: Optional[WPObject] = None
        types = self._load_types()
        # Probeer eerst pages en posts (meest voorkomend), dan de rest.
        ordered = ["pages", "posts"] + [b for b in types if b not in ("pages", "posts", "media")]
        for rest_base in ordered:
            endpoint = types.get(rest_base)
            if not endpoint:
                continue
            obj = self._find_by_slug(endpoint, rest_base, slug, url)
            if obj is not None:
                result = obj
                break

        if result is None:
            result = self._search_fallback(url)

        self._resolve_cache[key] = result
        return result

    def _find_by_slug(self, endpoint: str, rest_base: str, slug: str, url: str) -> Optional[WPObject]:
        if not slug:
            # Homepage of onduidelijke slug: alleen via link-match op de eerste pagina's.
            resp = self._request("GET", endpoint, params={"context": "edit", "per_page": 20})
        else:
            resp = self._request("GET", endpoint, params={"context": "edit", "slug": slug, "per_page": 10})
        if resp.status_code != 200:
            return None
        try:
            items = resp.json()
        except ValueError:
            return None
        if not isinstance(items, list):
            return None
        for item in items:
            link = item.get("link", "")
            if link and _same_page(link, url):
                return self._to_object(item, rest_base)
        # Fallback: precies één slug-match waarvan het laatste pad-segment ook
        # écht de slug is. Zo voorkomen we dat we een object met dezelfde slug
        # maar een heel ander (bewust anders) permalink-pad overschrijven.
        if slug and len(items) == 1:
            only = items[0]
            if _slug_from_url(only.get("link", "")) == slug:
                return self._to_object(only, rest_base)
        return None

    def _search_fallback(self, url: str) -> Optional[WPObject]:
        # Let op: het WordPress-zoekendpoint kent geen 'url'-parameter; we zoeken
        # op de slug en filteren daarna zelf op een exact URL-match.
        resp = self._request("GET", "wp/v2/search", params={"search": _slug_from_url(url), "per_page": 10})
        if resp.status_code != 200:
            return None
        try:
            items = resp.json()
        except ValueError:
            return None
        types = self._load_types()
        for item in items if isinstance(items, list) else []:
            if _same_page(item.get("url", ""), url):
                subtype = item.get("subtype", "")
                # subtype is de post-type-slug; zoek de bijbehorende rest_base op.
                rest_base = {"page": "pages", "post": "posts"}.get(subtype)
                if rest_base is None:
                    rest_base = "posts"
                    for base in types:
                        if base == subtype:
                            rest_base = base
                            break
                return WPObject(
                    id=int(item.get("id", 0)),
                    rest_base=rest_base,
                    link=item.get("url", url),
                    title=_render(item.get("title", "")),
                )
        return None

    def _to_object(self, item: dict, rest_base: str) -> WPObject:
        return WPObject(
            id=int(item.get("id", 0)),
            rest_base=rest_base,
            link=item.get("link", ""),
            title=_render(item.get("title", "")),
            raw=item,
        )

    def get_object(self, obj: WPObject) -> dict[str, Any]:
        """Haal het actuele object op in edit-context (inclusief meta)."""
        endpoint = self._load_types().get(obj.rest_base, f"wp/v2/{obj.rest_base}")
        resp = self._request("GET", f"{endpoint}/{obj.id}", params={"context": "edit"})
        if resp.status_code != 200:
            raise WPError(f"Kon object {obj.id} niet ophalen (HTTP {resp.status_code}).")
        return self._json(resp)

    # ---------- SEO-meta lezen/schrijven ----------

    def read_seo_meta(self, obj: WPObject) -> tuple[str, str]:
        """Actuele (title, description) uit de SEO-plugin-meta. ('','') als onbekend."""
        keys = SEO_META_KEYS.get(self.seo_plugin)
        if not keys:
            return "", ""
        data = self.get_object(obj)
        meta = data.get("meta") or {}
        return str(meta.get(keys[0], "") or ""), str(meta.get(keys[1], "") or "")

    def write_seo_title(self, obj: WPObject, value: str) -> None:
        self._write_meta(obj, SEO_META_KEYS.get(self.seo_plugin, (None, None))[0], value, "SEO-title")

    def write_seo_description(self, obj: WPObject, value: str) -> None:
        self._write_meta(obj, SEO_META_KEYS.get(self.seo_plugin, (None, None))[1], value, "meta description")

    def _write_meta(self, obj: WPObject, meta_key: Optional[str], value: str, label: str) -> None:
        if self.seo_plugin == AIOSEO or not meta_key:
            raise WPError(
                f"De {label} kan niet automatisch worden aangepast: de gedetecteerde "
                "SEO-plugin bewaart deze niet in postmeta die via REST schrijfbaar is "
                "(All in One SEO gebruikt een eigen database-tabel)."
            )
        endpoint = self._load_types().get(obj.rest_base, f"wp/v2/{obj.rest_base}")
        resp = self._request("POST", f"{endpoint}/{obj.id}", json={"meta": {meta_key: value}})
        if resp.status_code == 403:
            raise WPError(
                f"WordPress weigerde het schrijven van de {label} (403). Waarschijnlijk is "
                "de wp-seo-audit-bridge-plugin niet actief, of het metaveld is beschermd. "
                "Installeer/activeer de bridge (zie `wp-seo-audit bridge`)."
            )
        if resp.status_code not in (200, 201):
            raise WPError(f"Schrijven van de {label} mislukte (HTTP {resp.status_code}): {resp.text[:160]}")
        # Verifieer dat de waarde is opgeslagen (protected meta faalt soms stil).
        meta = (self._json(resp).get("meta") or {})
        if str(meta.get(meta_key, "")) != value:
            raise WPError(
                f"WordPress accepteerde het verzoek maar sloeg de {label} niet op. Dit "
                "gebeurt als het metaveld beschermd is en de bridge-plugin ontbreekt."
            )

    # ---------- media / alt-tekst ----------

    def resolve_media(self, src: str) -> Optional[WPObject]:
        """Zoek het media-object achter een afbeeldings-URL."""
        key = "media::" + normalize_url(src)
        if key in self._resolve_cache:
            return self._resolve_cache[key]
        result = self._resolve_media(src)
        self._resolve_cache[key] = result
        return result

    def _resolve_media(self, src: str) -> Optional[WPObject]:
        filename = src.rsplit("/", 1)[-1].split("?")[0]
        stem = _media_stem(filename)
        resp = self._request(
            "GET", "wp/v2/media",
            params={"search": stem, "per_page": 30, "context": "edit", "media_type": "image"},
        )
        if resp.status_code != 200:
            return None
        try:
            items = resp.json()
        except ValueError:
            return None
        for item in items if isinstance(items, list) else []:
            source_url = item.get("source_url", "")
            if source_url and _media_matches(source_url, src):
                return WPObject(
                    id=int(item.get("id", 0)),
                    rest_base="media",
                    link=source_url,
                    title=_render(item.get("title", "")),
                    raw=item,
                )
        return None

    def read_alt(self, media: WPObject) -> str:
        resp = self._request("GET", f"wp/v2/media/{media.id}", params={"context": "edit"})
        if resp.status_code != 200:
            # Niet stil "" teruggeven: dan zou de fixer denken dat er geen alt is en
            # een bestaande alt-tekst kunnen overschrijven. Als lezen faalt, stoppen we.
            raise WPError(
                f"Kon de huidige alt-tekst van media {media.id} niet ophalen (HTTP {resp.status_code}); "
                "deze afbeelding wordt overgeslagen om geen bestaande alt-tekst te overschrijven."
            )
        return str(self._json(resp).get("alt_text", "") or "")

    def write_alt(self, media: WPObject, value: str) -> None:
        resp = self._request("POST", f"wp/v2/media/{media.id}", json={"alt_text": value})
        if resp.status_code not in (200, 201):
            raise WPError(f"Alt-tekst schrijven mislukte (HTTP {resp.status_code}): {resp.text[:160]}")
        if str((self._json(resp)).get("alt_text", "")) != value:
            raise WPError("WordPress sloeg de alt-tekst niet op zoals verstuurd.")


# ---------- module-helpers ----------

def _slug_from_url(url: str) -> str:
    path = urlsplit(url).path.strip("/")
    if not path:
        return ""
    return path.split("/")[-1].lower()


def _same_page(a: str, b: str) -> bool:
    """Vergelijk twee URL's als 'dezelfde pagina' (www + trailing slash negeren)."""
    pa, pb = urlsplit(a), urlsplit(b)
    if strip_www(pa.netloc.lower()) != strip_www(pb.netloc.lower()):
        return False
    return pa.path.strip("/").lower() == pb.path.strip("/").lower()


def _media_stem(filename: str) -> str:
    import re

    stem = re.sub(r"\.(jpe?g|png|gif|webp|avif|svg|bmp)$", "", filename, flags=re.IGNORECASE)
    stem = re.sub(r"[-_]\d{2,4}x\d{2,4}$", "", stem)
    stem = re.sub(r"[-_]scaled$", "", stem)
    return stem.replace("-", " ").replace("_", " ").strip() or filename


def _media_matches(source_url: str, src: str) -> bool:
    """Match twee media-URL's, waarbij WordPress-maatsuffix en -scaled worden genegeerd.

    We vergelijken het volledige pad (map + bestandsnaam), niet alleen de
    bestandsnaam: gelijknamige afbeeldingen in verschillende uploadmappen
    (bijv. /uploads/2023/ en /uploads/2024/) mogen niet met elkaar verward worden.
    """
    import re

    def canon(u: str) -> str:
        path = urlsplit(u).path.lower()
        directory, _, name = path.rpartition("/")
        name = re.sub(r"\.(jpe?g|png|gif|webp|avif|svg|bmp)$", "", name)
        name = re.sub(r"-\d{2,4}x\d{2,4}$", "", name)
        name = re.sub(r"-scaled$", "", name)
        return f"{directory}/{name}"

    return canon(source_url) == canon(src)


def _render(value: Any) -> str:
    """Haal platte tekst uit een WP 'rendered'-veld of string."""
    if isinstance(value, dict):
        return str(value.get("rendered", "")).strip()
    return str(value or "").strip()
