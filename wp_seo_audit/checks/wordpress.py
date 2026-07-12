"""WordPress-specifieke checks: SEO-plugin, REST-beschikbaarheid, security."""
from __future__ import annotations

from ..models import Finding, Priority
from .base import Check


class WordPressChecks(Check):
    name = "WordPress-specifiek"
    category = "wordpress"

    def run(self, ctx) -> list[Finding]:
        wp = ctx.wp
        if not wp.is_wordpress:
            return []
        out: list[Finding] = []

        if not wp.seo_plugin:
            out.append(Finding(
                code="WP_NO_SEO_PLUGIN", priority=Priority.P1, category=self.category,
                title="Geen SEO-plugin gedetecteerd",
                description="De site draait op WordPress, maar er is geen bekende SEO-plugin (Yoast, Rank Math, "
                            "SEOPress, AIOSEO) herkend. Zo'n plugin regelt titels, meta descriptions, sitemaps, "
                            "canonicals en schema centraal. Zonder plugin kan dit programma titels en "
                            "meta-descriptions ook niet automatisch aanpassen (alt-teksten wél).",
                recommendation="Installeer een SEO-plugin (bijv. Yoast SEO of Rank Math) en configureer de basis.",
                impact=4, effort=2, urls=[ctx.base_url],
            ))

        if not wp.rest_available:
            out.append(Finding(
                code="WP_REST_UNAVAILABLE", priority=Priority.P2, category=self.category,
                title="WordPress REST API niet bereikbaar",
                description="De REST API (/wp-json/) reageerde niet. Die is nodig om fixes automatisch door te "
                            "voeren; nu kunnen aanpassingen alleen handmatig. Soms blokkeert een "
                            "security-plugin of firewall de REST API.",
                recommendation="Controleer of de REST API bereikbaar is (security-plugins/firewall) als je "
                               "automatische fixes wilt gebruiken.",
                impact=2, effort=2, urls=[ctx.base_url + "/wp-json/"],
            ))

        if wp.generator_version:
            out.append(Finding(
                code="WP_VERSION_LEAK", priority=Priority.P3, category=self.category,
                title="WordPress-versie is zichtbaar",
                description=f"De WordPress-versie ({wp.generator_version}) lekt via de generator-meta of headers. "
                            "Dat maakt het aanvallers makkelijker om gerichte exploits voor die versie te "
                            "proberen.",
                recommendation="Verberg de generator-versie (veel security-/SEO-plugins hebben hiervoor een optie) "
                               "en houd WordPress up-to-date.",
                impact=1, effort=1, urls=[ctx.base_url],
            ))

        if wp.xmlrpc_open:
            out.append(Finding(
                code="WP_XMLRPC_OPEN", priority=Priority.P2, category=self.category,
                title="xmlrpc.php staat open",
                description="Het bestand xmlrpc.php reageert op verzoeken. Het wordt zelden nog gebruikt maar is "
                            "een bekend doelwit voor brute-force- en DDoS-aanvallen.",
                recommendation="Schakel XML-RPC uit als je het niet gebruikt (via een security-plugin of "
                               "serverregel).",
                impact=2, effort=1, urls=[ctx.base_url + "/xmlrpc.php"],
            ))

        if wp.users_endpoint_open:
            out.append(Finding(
                code="WP_USER_ENUM", priority=Priority.P2, category=self.category,
                title="Gebruikersnamen zijn opvraagbaar via de REST API",
                description="Het endpoint /wp-json/wp/v2/users geeft publiek gebruikersnamen/-slugs prijs. Dat is "
                            "de helft van een inloggegeven en vergemakkelijkt brute-force-aanvallen.",
                recommendation="Beperk het users-endpoint (security-plugin) en gebruik afwijkende weergavenamen, "
                               "zodat de inlognaam niet lekt.",
                impact=2, effort=2, urls=[ctx.base_url + "/wp-json/wp/v2/users"],
            ))
        return out
