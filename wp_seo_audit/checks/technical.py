"""Technische SEO-basis: HTTPS, indexatie, robots, sitemaps, canonicals, meta-head."""
from __future__ import annotations

import re
from urllib.parse import urlsplit, urlunsplit

from ..models import Finding, Priority
from ..urlutils import normalize_url, same_site, slash_key as _slash_key, strip_www
from .base import Check
from ._util import clean, examples, get_canonicals, get_meta_robots, pages_label

# Vaste, vrijwel zeker niet-bestaande padnaam voor de soft-404-probe.
_PROBE_PATH = "/wp-seo-audit-bestaat-niet-x9f2q3"


class TechnicalChecks(Check):
    name = "Technische basis"
    category = "techniek"

    def run(self, ctx) -> list[Finding]:
        out: list[Finding] = []
        out += self._https(ctx)
        out += self._mixed_content(ctx)
        out += self._www_consistency(ctx)
        out += self._indexation(ctx)
        out += self._robots(ctx)
        out += self._sitemaps(ctx)
        out += self._canonicals(ctx)
        out += self._head_meta(ctx)
        out += self._favicon(ctx)
        out += self._custom_404(ctx)
        out += self._redirect_chains(ctx)
        out += self._hreflang(ctx)
        return out

    # ---------------- HTTPS ----------------

    def _https(self, ctx) -> list[Finding]:
        out = []
        if urlsplit(ctx.base_url).scheme != "https":
            out.append(Finding(
                code="HTTPS_MISSING", priority=Priority.P0, category=self.category,
                title="Site draait niet op HTTPS",
                description="De site is opgevraagd via http:// zonder werkende https-variant. HTTPS is een "
                            "rankingfactor en browsers markeren http-sites als 'niet veilig'.",
                recommendation="Installeer een (gratis) SSL-certificaat en dwing https af met een 301-redirect.",
                impact=5, effort=3, urls=[ctx.base_url],
            ))
            return out
        # http→https redirect controleren.
        http_url = "http://" + urlsplit(ctx.base_url).netloc + "/"
        resp = ctx.http.get(http_url, allow_redirects=True)
        if resp is not None and resp.status_code == 200:
            final = getattr(resp, "url", "")
            if final.startswith("http://"):
                out.append(Finding(
                    code="HTTP_NOT_REDIRECTED", priority=Priority.P1, category=self.category,
                    title="http:// wordt niet doorgestuurd naar https://",
                    description=f"De http-versie ({http_url}) geeft een 200-status en stuurt niet door naar https. "
                                "Dan bestaan beide versies naast elkaar, wat dubbele content en onveilige "
                                "verbindingen oplevert.",
                    recommendation="Stel een 301-redirect in van alle http-URL's naar hun https-equivalent.",
                    impact=4, effort=2, urls=[http_url],
                ))
        return out

    def _mixed_content(self, ctx) -> list[Finding]:
        if urlsplit(ctx.base_url).scheme != "https":
            return []
        affected = []
        for p in ctx.html_pages:
            if not p.final_url.startswith("https://"):
                continue
            soup = p.soup
            if soup is None:
                continue
            # Alleen écht ingeladen resources tellen mee als mixed content — dus
            # img/script/iframe/audio/video/source[src], link[href] (stylesheets/icons)
            # en object[data]. Gewone <a href="http://...">-links zijn GEEN mixed
            # content en worden bewust genegeerd.
            insecure = False
            for tag, attr in (("img", "src"), ("script", "src"), ("iframe", "src"),
                              ("audio", "src"), ("video", "src"), ("source", "src"),
                              ("embed", "src"), ("object", "data"), ("link", "href")):
                for el in soup.find_all(tag):
                    val = (el.get(attr) or "").strip().lower()
                    if val.startswith("http://"):
                        insecure = True
                        break
                if insecure:
                    break
            if insecure:
                affected.append(p.final_url)
        if not affected:
            return []
        return [Finding(
            code="MIXED_CONTENT", priority=Priority.P1, category=self.category,
            title="Mixed content op https-pagina's",
            description=(
                f"{pages_label(len(affected))} laden resources (afbeeldingen, scripts of stylesheets) via "
                f"onveilig http://. Browsers blokkeren die of tonen een waarschuwing. "
                f"Voorbeelden: {examples(affected)}."
            ),
            recommendation="Verwijs alle resources naar https:// (of protocol-relatief) en controleer hardcoded "
                           "http-links in thema en content.",
            impact=4, effort=2, urls=affected,
        )]

    def _www_consistency(self, ctx) -> list[Finding]:
        parts = urlsplit(ctx.base_url)
        host = parts.netloc
        other_host = host[4:] if host.startswith("www.") else "www." + host
        other = urlunsplit((parts.scheme, other_host, "/", "", ""))
        resp = ctx.http.get(other, allow_redirects=False)
        if resp is None:
            return []
        # 200 zonder redirect op de andere variant → beide bereikbaar zonder canonicalisatie.
        if resp.status_code == 200:
            return [Finding(
                code="WWW_INCONSISTENT", priority=Priority.P2, category=self.category,
                title="www- en non-www-versie bestaan beide",
                description=f"Zowel {ctx.base_url} als {other} geeft een 200-status zonder door te sturen. "
                            "Zoekmachines zien dat als twee sites met dezelfde content (dubbele content).",
                recommendation="Kies één voorkeursvariant (met of zonder www) en stuur de andere met een "
                               "301-redirect door.",
                impact=3, effort=2, urls=[ctx.base_url, other],
            )]
        return []

    # ---------------- indexatie ----------------

    def _indexation(self, ctx) -> list[Finding]:
        out = []
        noindex_pages = []
        home_noindex = False
        home_norm = normalize_url(ctx.base_url + "/")
        for p in ctx.html_pages:
            robots = get_meta_robots(p)
            x_robots = (p.headers.get("x-robots-tag") or "").lower()
            if "noindex" in robots or "noindex" in x_robots:
                noindex_pages.append(p.final_url)
                if normalize_url(p.final_url) == home_norm or normalize_url(p.url) == home_norm:
                    home_noindex = True
        if noindex_pages:
            desc = (
                f"{pages_label(len(noindex_pages))} staan op 'noindex' en worden dus uit de zoekresultaten "
                f"geweerd. Voorbeelden: {examples(noindex_pages)}."
            )
            if home_noindex:
                desc += " LET OP: de homepage staat op noindex — dat weert de hele site uit Google."
            out.append(Finding(
                code="NOINDEX_PAGE", priority=Priority.P0, category=self.category,
                title="Pagina's op noindex" + (" (incl. homepage!)" if home_noindex else ""),
                description=desc,
                recommendation="Controleer of noindex bedoeld is. Verwijder het van pagina's die wél gevonden "
                               "moeten worden (zeker de homepage en belangrijke landingspagina's).",
                impact=5 if home_noindex else 4, effort=1, urls=noindex_pages,
            ))
        return out

    def _robots(self, ctx) -> list[Finding]:
        out = []
        if ctx.robots_status == 200 and ctx.robots_txt:
            if self._robots_blocks_all(ctx.robots_txt):
                out.append(Finding(
                    code="ROBOTS_BLOCKS_ALL", priority=Priority.P0, category=self.category,
                    title="robots.txt blokkeert de hele site",
                    description="De robots.txt bevat 'Disallow: /' voor alle bots (User-agent: *). Daarmee vraag "
                                "je zoekmachines de complete site niet te crawlen.",
                    recommendation="Verwijder de regel 'Disallow: /' tenzij de site bewust afgeschermd moet zijn "
                                   "(bijv. een testomgeving).",
                    impact=5, effort=1, urls=[ctx.base_url + "/robots.txt"],
                ))
        elif ctx.robots_status in (0, 404):
            out.append(Finding(
                code="ROBOTS_MISSING", priority=Priority.P3, category=self.category,
                title="Geen robots.txt gevonden",
                description="Er is geen robots.txt aangetroffen. Dat is niet kritiek, maar met een robots.txt "
                            "kun je crawlers sturen en je sitemap aanwijzen.",
                recommendation="Plaats een eenvoudige robots.txt met een verwijzing naar je XML-sitemap.",
                impact=1, effort=1, urls=[ctx.base_url + "/robots.txt"],
            ))
        return out

    def _robots_blocks_all(self, text: str) -> bool:
        # Zoek binnen het User-agent: * blok naar een kale Disallow: /
        current_ua = None
        blocks_all = False
        for line in text.splitlines():
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            m = re.match(r"(?i)user-agent\s*:\s*(.+)", line)
            if m:
                current_ua = m.group(1).strip()
                continue
            m = re.match(r"(?i)disallow\s*:\s*(.*)", line)
            if m and current_ua == "*" and m.group(1).strip() == "/":
                blocks_all = True
        return blocks_all

    def _sitemaps(self, ctx) -> list[Finding]:
        out = []
        good = [s for s in ctx.sitemaps if s.status == 200 and not s.error]
        errored = [s for s in ctx.sitemaps if s.status not in (0,) and s.error]

        if not ctx.sitemaps or (not good and not ctx.sitemap_urls):
            out.append(Finding(
                code="SITEMAP_MISSING", priority=Priority.P1, category=self.category,
                title="Geen (bruikbare) XML-sitemap gevonden",
                description="Er is geen werkende XML-sitemap aangetroffen (geprobeerd via robots.txt en de "
                            "standaardlocaties). Een sitemap helpt zoekmachines al je pagina's te ontdekken.",
                recommendation="Genereer een XML-sitemap (WordPress/Yoast/Rank Math doen dit automatisch) en meld "
                               "die aan in Google Search Console.",
                impact=3, effort=2, urls=[ctx.base_url],
            ))
            return out

        if errored:
            out.append(Finding(
                code="SITEMAP_ERROR", priority=Priority.P1, category=self.category,
                title="Sitemap bevat fouten",
                description="Een gevonden sitemap kon niet correct worden gelezen: "
                            + "; ".join(f"{s.url} ({s.error})" for s in errored[:3]),
                recommendation="Herstel de sitemap zodat hij geldige XML met <loc>-URL's bevat.",
                impact=3, effort=2, urls=[s.url for s in errored],
            ))

        # Sitemap niet in robots.txt gemeld?
        if good and ctx.robots_txt and "sitemap:" not in ctx.robots_txt.lower():
            out.append(Finding(
                code="SITEMAP_NOT_IN_ROBOTS", priority=Priority.P3, category=self.category,
                title="Sitemap niet vermeld in robots.txt",
                description="Er is een sitemap, maar robots.txt bevat geen 'Sitemap:'-regel. Sommige crawlers "
                            "vinden je sitemap dan minder snel.",
                recommendation="Voeg 'Sitemap: <url>' toe aan robots.txt.",
                impact=1, effort=1, urls=[ctx.base_url + "/robots.txt"],
            ))

        # Dode URL's in de sitemap (sample).
        out += self._sitemap_broken_urls(ctx)
        return out

    def _sitemap_broken_urls(self, ctx) -> list[Finding]:
        crawled = {_slash_key(p.final_url) for p in ctx.pages}
        crawled |= {_slash_key(p.url) for p in ctx.pages}
        sample = [u for u in list(ctx.sitemap_urls) if _slash_key(u) not in crawled][:25]
        broken = []
        for u in sample:
            # status_of volgt redirects, dus dit signaleert dode URL's (4xx/5xx/fout).
            # Redirect-detectie zou een aparte niet-volgende HEAD vergen; dat doen we
            # bewust niet om de audit licht te houden.
            status = ctx.http.status_of(u, ctx.resource_status)
            if status == 0 or status >= 400:
                broken.append((u, status))
        if not broken:
            return []
        return [Finding(
            code="SITEMAP_BROKEN_URLS", priority=Priority.P2, category=self.category,
            title="Sitemap verwijst naar dode URL's",
            description=(
                f"{pages_label(len(broken))} uit de sitemap geven een foutstatus (4xx/5xx) of zijn onbereikbaar. "
                "Een sitemap hoort alleen live, canonieke 200-URL's te bevatten. "
                + "Voorbeelden: " + ", ".join(f"{u} → {s or 'netwerkfout'}" for u, s in broken[:3]) + "."
            ),
            recommendation="Verwijder dode URL's uit de sitemap; neem alleen definitieve 200-URL's op.",
            impact=2, effort=2, urls=[u for u, _ in broken],
        )]

    # ---------------- canonicals ----------------

    def _canonicals(self, ctx) -> list[Finding]:
        out = []
        missing, mismatch, multiple = [], [], []
        for p in ctx.html_pages:
            cans = get_canonicals(p)
            if not cans:
                missing.append(p.final_url)
            elif len(cans) > 1:
                multiple.append(p.final_url)
            else:
                if self._canonical_mismatch(cans[0], p.final_url):
                    mismatch.append((p.final_url, cans[0]))
        if missing:
            out.append(Finding(
                code="CANONICAL_MISSING", priority=Priority.P2, category=self.category,
                title="Canonical-tag ontbreekt",
                description=(
                    f"{pages_label(len(missing))} hebben geen <link rel=\"canonical\">. Zonder canonical kan "
                    "dezelfde inhoud via meerdere URL's als duplicaat worden gezien. "
                    f"Voorbeelden: {examples(missing)}."
                ),
                recommendation="Voeg op elke pagina een self-referencing canonical toe (SEO-plugins doen dit "
                               "meestal automatisch).",
                impact=3, effort=2, urls=missing,
            ))
        if mismatch:
            out.append(Finding(
                code="CANONICAL_MISMATCH", priority=Priority.P1, category=self.category,
                title="Canonical wijst naar een andere URL",
                description=(
                    f"{pages_label(len(mismatch))} hebben een canonical die naar een andere URL wijst dan de "
                    "pagina zelf. Als dat onbedoeld is, vertel je Google de pagina niet te indexeren. "
                    + "Voorbeelden: " + ", ".join(f"{u} → {c}" for u, c in mismatch[:3]) + "."
                ),
                recommendation="Controleer of de canonical klopt. Voor unieke pagina's hoort de canonical naar de "
                               "pagina zelf te wijzen.",
                impact=4, effort=2, urls=[u for u, _ in mismatch],
            ))
        if multiple:
            out.append(Finding(
                code="CANONICAL_MULTIPLE", priority=Priority.P1, category=self.category,
                title="Meerdere canonical-tags",
                description=(
                    f"{pages_label(len(multiple))} bevatten meer dan één canonical-tag. Zoekmachines negeren dan "
                    f"vaak alle canonicals. Voorbeelden: {examples(multiple)}."
                ),
                recommendation="Zorg voor precies één canonical per pagina (let op dubbele SEO-plugins of "
                               "thema-code).",
                impact=3, effort=2, urls=multiple,
            ))
        return out

    def _canonical_mismatch(self, canonical: str, final_url: str) -> bool:
        try:
            c = normalize_url(canonical)
            f = normalize_url(final_url)
        except Exception:
            return False
        # Vergelijk op host + pad (www en trailing slash genegeerd). De querystring
        # tellen we NIET mee: een canonical die naar de schone URL zonder tracking-
        # of filterparameters wijst is juist correct gedrag, geen fout.
        def key(u):
            parts = urlsplit(u)
            return (strip_www(parts.netloc), parts.path.rstrip("/") or "/")
        return key(c) != key(f)

    # ---------------- head-meta ----------------

    def _head_meta(self, ctx) -> list[Finding]:
        out = []
        no_viewport, no_lang, no_charset = [], [], []
        for p in ctx.html_pages:
            soup = p.soup
            if soup is None:
                continue
            if not soup.find("meta", attrs={"name": re.compile(r"^viewport$", re.I)}):
                no_viewport.append(p.final_url)
            html_tag = soup.find("html")
            if html_tag is None or not (html_tag.get("lang") or "").strip():
                no_lang.append(p.final_url)
            if not self._has_charset(soup):
                no_charset.append(p.final_url)
        if no_viewport:
            out.append(Finding(
                code="VIEWPORT_MISSING", priority=Priority.P1, category=self.category,
                title="Viewport-meta ontbreekt",
                description=(
                    f"{pages_label(len(no_viewport))} missen <meta name=\"viewport\">. Zonder viewport schaalt de "
                    "pagina slecht op mobiel, wat de mobielvriendelijkheid (een rankingfactor) schaadt. "
                    f"Voorbeelden: {examples(no_viewport)}."
                ),
                recommendation="Voeg <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"> toe "
                               "aan de <head> (vrijwel elk modern thema doet dit).",
                impact=4, effort=1, urls=no_viewport,
            ))
        if no_lang:
            out.append(Finding(
                code="LANG_ATTR_MISSING", priority=Priority.P2, category=self.category,
                title="lang-attribuut ontbreekt op <html>",
                description=(
                    f"{pages_label(len(no_lang))} hebben geen lang-attribuut op de <html>-tag. Dat helpt "
                    f"zoekmachines en schermlezers de taal te bepalen. Voorbeelden: {examples(no_lang)}."
                ),
                recommendation="Zet bijv. <html lang=\"nl\"> (in WordPress via de site-taal geregeld).",
                impact=2, effort=1, urls=no_lang,
            ))
        if no_charset:
            out.append(Finding(
                code="CHARSET_MISSING", priority=Priority.P3, category=self.category,
                title="Charset-declaratie ontbreekt",
                description=(
                    f"{pages_label(len(no_charset))} declareren geen tekenset (<meta charset>). Dat kan tot "
                    f"verkeerd weergegeven tekens leiden. Voorbeelden: {examples(no_charset)}."
                ),
                recommendation="Voeg <meta charset=\"utf-8\"> als eerste element in de <head> toe.",
                impact=1, effort=1, urls=no_charset,
            ))
        return out

    def _has_charset(self, soup) -> bool:
        for meta in soup.find_all("meta"):
            if (meta.get("charset") or "").strip():
                return True
            if (meta.get("http-equiv") or "").strip().lower() == "content-type":
                return True
        return False

    def _favicon(self, ctx) -> list[Finding]:
        # Als een van de pagina's een icon-link heeft, is het goed.
        for p in ctx.html_pages:
            soup = p.soup
            if soup is None:
                continue
            for link in soup.find_all("link"):
                rel = link.get("rel")
                rel_str = " ".join(rel) if isinstance(rel, list) else str(rel or "")
                if "icon" in rel_str.lower():
                    return []
        # Geen icon-link: check /favicon.ico.
        status = ctx.http.status_of(ctx.base_url + "/favicon.ico", ctx.resource_status)
        if status == 200:
            return []
        return [Finding(
            code="FAVICON_MISSING", priority=Priority.P3, category=self.category,
            title="Favicon ontbreekt",
            description="Er is geen favicon gevonden (geen icon-link en /favicon.ico geeft geen 200). Een favicon "
                        "versterkt herkenbaarheid in tabbladen, bladwijzers en zoekresultaten.",
            recommendation="Stel een favicon in (in WordPress via Weergave → Aanpassen → Site-identiteit).",
            impact=1, effort=1, urls=[ctx.base_url],
        )]

    def _custom_404(self, ctx) -> list[Finding]:
        url = ctx.base_url + _PROBE_PATH
        resp = ctx.http.get(url, allow_redirects=True)
        if resp is None:
            return []
        if resp.status_code == 200:
            return [Finding(
                code="CUSTOM_404_MISSING", priority=Priority.P1, category=self.category,
                title="Onbekende URL's geven status 200 (soft 404)",
                description=f"Een niet-bestaande URL ({url}) geeft HTTP 200 in plaats van 404. Zulke 'soft 404's' "
                            "verspillen crawlbudget en kunnen lege pagina's laten indexeren.",
                recommendation="Zorg dat niet-bestaande URL's een echte 404-status teruggeven met een nette "
                               "404-pagina.",
                impact=3, effort=2, urls=[url],
            )]
        if resp.status_code not in (404, 410):
            return [Finding(
                code="CUSTOM_404_MISSING", priority=Priority.P2, category=self.category,
                title=f"Onbekende URL's geven status {resp.status_code} in plaats van 404",
                description=f"Een niet-bestaande URL ({url}) geeft HTTP {resp.status_code}. Verwacht wordt 404 (of "
                            "410). Een afwijkende status kan crawlers in verwarring brengen.",
                recommendation="Laat niet-bestaande pagina's netjes met 404 antwoorden.",
                impact=2, effort=2, urls=[url],
            )]
        return []

    def _redirect_chains(self, ctx) -> list[Finding]:
        chained = [p.final_url for p in ctx.pages if len(p.redirect_chain) >= 2]
        if not chained:
            return []
        return [Finding(
            code="REDIRECT_CHAIN", priority=Priority.P2, category=self.category,
            title="Redirectketens gevonden",
            description=(
                f"{pages_label(len(chained))} worden via twee of meer redirects bereikt. Elke extra stap kost "
                f"snelheid en verwatert linkwaarde. Voorbeelden: {examples(chained)}."
            ),
            recommendation="Kort redirectketens in tot één directe 301 van de oude naar de definitieve URL.",
            impact=2, effort=2, urls=chained,
        )]

    def _hreflang(self, ctx) -> list[Finding]:
        pages_with_hreflang = []
        issues = []
        # Geldige BCP 47-taalcode voor hreflang: taal (2–3 letters), optioneel een
        # script-subtag (4 letters, bv. zh-Hant) en optioneel een regio (2 letters
        # óf 3 cijfers/UN-M49, bv. nl-BE of es-419). Plus de speciale waarde x-default.
        valid = re.compile(r"^([a-z]{2,3})(-[a-z]{4})?(-([a-z]{2}|\d{3}))?$|^x-default$", re.I)
        for p in ctx.html_pages:
            soup = p.soup
            if soup is None:
                continue
            langs = []
            for link in soup.find_all("link"):
                rel = link.get("rel")
                rel_str = " ".join(rel) if isinstance(rel, list) else str(rel or "")
                if "alternate" in rel_str.lower() and link.get("hreflang"):
                    langs.append((link.get("hreflang") or "").strip())
            if not langs:
                continue
            pages_with_hreflang.append(p.final_url)
            invalid = [l for l in langs if not valid.match(l)]
            if invalid:
                issues.append((p.final_url, f"ongeldige taalcodes: {', '.join(invalid)}"))
        if not issues:
            return []
        return [Finding(
            code="HREFLANG_INVALID", priority=Priority.P2, category=self.category,
            title="Hreflang-implementatie bevat fouten",
            description=(
                f"{pages_label(len(issues))} hebben hreflang-tags met problemen. Onjuiste hreflang zorgt dat de "
                "verkeerde taalversie in de zoekresultaten verschijnt. "
                + "Voorbeelden: " + "; ".join(f"{u} ({why})" for u, why in issues[:3]) + "."
            ),
            recommendation="Gebruik geldige taal(-regio)codes (bijv. nl, nl-BE, en, es-419, zh-Hant) en laat elke "
                           "taalversie wederkerig naar de andere verwijzen. Een x-default is optioneel maar aan te raden.",
            impact=3, effort=3, urls=[u for u, _ in issues],
        )]
