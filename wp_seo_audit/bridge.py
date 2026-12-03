"""Genereert de 'wp-seo-audit-bridge' WordPress-plugin.

SEO-plugins (Yoast, Rank Math, SEOPress) bewaren hun title/description in
*protected* postmeta. WordPress staat schrijven van protected meta via de REST
API standaard niet toe. Deze kleine plugin registreert exact die metavelden met
`show_in_rest` en een `auth_callback` die alleen gebruikers met bewerkrechten
toelaat, plus een read-only ping-endpoint zodat de fixer kan controleren of de
bridge actief is.

De plugin is bewust minimaal en leesbaar: de sitebeheerder kan hem inspecteren
voordat hij hem installeert. Hij verandert niets aan de site behalve dat drie
bestaande metavelden via REST leesbaar/schrijfbaar worden voor redacteuren.
"""
from __future__ import annotations

PLUGIN_VERSION = "1.0.0"

_PLUGIN_PHP = r"""<?php
/**
 * Plugin Name: wp-seo-audit bridge
 * Description: Maakt de SEO-title en meta-description van Yoast, Rank Math en SEOPress
 *              schrijfbaar via de WordPress REST API voor gebruikers met bewerkrechten.
 *              Gegenereerd door wp-seo-audit. Verwijder deze plugin als je hem niet meer nodig hebt.
 * Version: %VERSION%
 * Author: wp-seo-audit
 * License: MIT
 */

if (!defined('ABSPATH')) {
    exit; // Directe toegang blokkeren.
}

/**
 * Alleen gebruikers die dit specifieke object mogen bewerken, mogen de meta schrijven.
 */
function wpsa_meta_auth_callback($allowed, $meta_key, $object_id, $user_id, $cap, $caps) {
    return current_user_can('edit_post', $object_id);
}

/**
 * Registreer één protected metaveld voor alle publieke post-typen die REST ondersteunen.
 */
function wpsa_register_meta_key($meta_key) {
    $post_types = get_post_types(array('public' => true, 'show_in_rest' => true), 'names');
    foreach ($post_types as $post_type) {
        register_post_meta($post_type, $meta_key, array(
            'type'          => 'string',
            'single'        => true,
            'show_in_rest'  => true,
            'auth_callback' => 'wpsa_meta_auth_callback',
        ));
    }
}

add_action('init', function () {
    // Yoast SEO
    wpsa_register_meta_key('_yoast_wpseo_title');
    wpsa_register_meta_key('_yoast_wpseo_metadesc');
    // Rank Math
    wpsa_register_meta_key('rank_math_title');
    wpsa_register_meta_key('rank_math_description');
    // SEOPress
    wpsa_register_meta_key('_seopress_titles_title');
    wpsa_register_meta_key('_seopress_titles_desc');
});

/**
 * Read-only ping-endpoint zodat wp-seo-audit kan zien of de bridge actief is
 * en welke SEO-plugin de site gebruikt.
 */
add_action('rest_api_init', function () {
    register_rest_route('wp-seo-audit/v1', '/ping', array(
        'methods'             => 'GET',
        'permission_callback' => function () {
            return current_user_can('edit_posts');
        },
        'callback'            => function () {
            $seo = 'none';
            if (defined('WPSEO_VERSION') || is_plugin_active_wpsa('wordpress-seo/wp-seo.php')) {
                $seo = 'yoast';
            } elseif (class_exists('RankMath') || is_plugin_active_wpsa('seo-by-rank-math/rank-math.php')) {
                $seo = 'rankmath';
            } elseif (defined('SEOPRESS_VERSION') || is_plugin_active_wpsa('wp-seopress/seopress.php')) {
                $seo = 'seopress';
            } elseif (defined('AIOSEO_VERSION')) {
                $seo = 'aioseo';
            }
            return array(
                'ok'         => true,
                'plugin'     => 'wp-seo-audit-bridge',
                'version'    => '%VERSION%',
                'seo_plugin' => $seo,
            );
        },
    ));
});

/**
 * is_plugin_active() zit in wp-admin; deze helper werkt ook buiten admin-context.
 */
function is_plugin_active_wpsa($plugin) {
    return in_array($plugin, (array) get_option('active_plugins', array()), true);
}
"""


def render_plugin() -> str:
    """Geef de volledige PHP-broncode van de bridge-plugin terug."""
    return _PLUGIN_PHP.replace("%VERSION%", PLUGIN_VERSION)


INSTALL_INSTRUCTIONS = """\
Installatie van de wp-seo-audit-bridge-plugin
=============================================

De bridge maakt de SEO-title en meta-description van je SEO-plugin schrijfbaar
via de REST API. Zonder deze plugin kan wp-seo-audit die velden niet automatisch
aanpassen (alt-teksten van afbeeldingen werken wél zonder bridge).

Kies één van de volgende manieren:

A. Als must-use plugin (aanbevolen, laadt automatisch, niet per ongeluk uit te schakelen)
   1. Maak de map  wp-content/mu-plugins/  aan als die nog niet bestaat.
   2. Plaats het gegenereerde bestand daar als  wp-seo-audit-bridge.php
   3. Klaar — must-use plugins zijn direct actief.

B. Als gewone plugin
   1. Plaats het bestand in  wp-content/plugins/wp-seo-audit-bridge/wp-seo-audit-bridge.php
   2. Ga in wp-admin naar Plugins en activeer 'wp-seo-audit bridge'.

Controle:
   Draai daarna  `wp-seo-audit fix <plan.json> --check`  — die meldt of de bridge
   actief is en of je credentials werken.

Verwijderen:
   Verwijder simpelweg het bestand (of deactiveer de plugin). De bridge voegt
   niets toe aan je site behalve REST-toegang tot bestaande SEO-metavelden.
"""
