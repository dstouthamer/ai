"""Lokale test-servers: de fixture-website en een mock WordPress REST API.

Beide draaien in een achtergrond-thread op 127.0.0.1 en worden door de tests
gestart/gestopt via context managers.
"""
from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs

from tests import fixture_site


class _Server:
    def __init__(self, handler_cls):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        self.port = self.httpd.server_address[1]
        self.host = f"127.0.0.1:{self.port}"
        self.base_url = f"http://{self.host}"
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


# ---------------------------------------------------------------- fixture site

def make_fixture_server() -> _Server:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # stil
            pass

        def _sub(self, text: str) -> str:
            return text.replace("SITEHOST", self.headers.get("Host", "127.0.0.1"))

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/robots.txt":
                return self._send(200, "text/plain", self._sub(fixture_site.ROBOTS_TXT))
            if path == "/sitemap.xml":
                return self._send(200, "application/xml", self._sub(fixture_site.SITEMAP_XML))
            if path.startswith("/img/"):
                # Nep-afbeelding: 1x1 png-achtige bytes, met content-length.
                return self._send_bytes(200, "image/jpeg", b"\xff\xd8\xff\xe0" + b"0" * 1200)
            if path in fixture_site.PAGES:
                ctype, body = fixture_site.PAGES[path]
                return self._send(200, ctype, self._sub(body), extra={"Content-Encoding": "gzip-mock-off"})
            # /kapot-doel en al het andere: 404 met een echte HTML-404-pagina.
            return self._send(404, "text/html", "<html><head><title>404</title></head>"
                              "<body><h1>Niet gevonden</h1></body></html>")

        def do_HEAD(self):
            path = urlsplit(self.path).path
            if path in fixture_site.PAGES or path in ("/robots.txt", "/sitemap.xml") or path.startswith("/img/"):
                self.send_response(200)
                if path.startswith("/img/"):
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", "1204")
                else:
                    self.send_header("Content-Type", "text/html")
                self.end_headers()
            else:
                self.send_response(404)
                self.end_headers()

        def _send(self, code, ctype, body, extra=None):
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype + ("; charset=utf-8" if "html" in ctype else ""))
            self.send_header("Content-Length", str(len(data)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _send_bytes(self, code, ctype, data):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return _Server(Handler)


# ------------------------------------------------------------- mock WordPress

class MockWPState:
    """In-memory WordPress-toestand die de mock REST API bedient."""

    def __init__(self, base_url: str, seo_plugin: str = "yoast", with_bridge: bool = True):
        self.base_url = base_url
        self.seo_plugin = seo_plugin
        self.with_bridge = with_bridge
        self.meta_keys = {
            "yoast": ("_yoast_wpseo_title", "_yoast_wpseo_metadesc"),
            "rankmath": ("rank_math_title", "rank_math_description"),
            "seopress": ("_seopress_titles_title", "_seopress_titles_desc"),
        }.get(seo_plugin, ("_yoast_wpseo_title", "_yoast_wpseo_metadesc"))
        # posts/pages met slug, link en meta
        self.objects = {
            1: {"id": 1, "rest_base": "pages", "slug": "over-ons",
                "link": f"{base_url}/over-ons", "title": "Over ons",
                "meta": {self.meta_keys[0]: "", self.meta_keys[1]: ""}},
            2: {"id": 2, "rest_base": "pages", "slug": "diensten",
                "link": f"{base_url}/diensten", "title": "Diensten",
                "meta": {self.meta_keys[0]: "", self.meta_keys[1]: ""}},
            3: {"id": 3, "rest_base": "posts", "slug": "blauwe-widget",
                "link": f"{base_url}/product/blauwe-widget", "title": "Blauwe widget",
                "meta": {self.meta_keys[0]: "", self.meta_keys[1]: ""}},
        }
        self.media = {
            10: {"id": 10, "source_url": f"{base_url}/img/blauwe-widget-800x600.jpg",
                 "alt_text": "", "title": "blauwe widget", "media_type": "image"},
            11: {"id": 11, "source_url": f"{base_url}/img/rode-widget-800x600.jpg",
                 "alt_text": "", "title": "rode widget", "media_type": "image"},
        }
        self.writes: list[tuple[str, int, dict]] = []  # audit-trail van schrijfacties


def make_wp_server(state: MockWPState) -> _Server:
    meta0, meta1 = state.meta_keys

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        # --- auth ---
        def _authed(self) -> bool:
            return bool(self.headers.get("Authorization", "").startswith("Basic "))

        def _json(self, code, payload):
            data = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _body_json(self):
            length = int(self.headers.get("Content-Length", 0) or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                return json.loads(raw or b"{}")
            except json.JSONDecodeError:
                return {}

        def do_GET(self):
            u = urlsplit(self.path)
            path = u.path
            q = parse_qs(u.query)

            if path == "/wp-json/":
                return self._json(200, {"namespaces": ["wp/v2", "wp-seo-audit/v1"],
                                        "name": "Mock WP", "url": state.base_url})
            if path == "/wp-json/wp-seo-audit/v1/ping":
                if not state.with_bridge:
                    return self._json(404, {"code": "rest_no_route"})
                if not self._authed():
                    return self._json(401, {"code": "rest_forbidden"})
                return self._json(200, {"ok": True, "plugin": "wp-seo-audit-bridge",
                                        "version": "1.0.0", "seo_plugin": state.seo_plugin})
            if path == "/wp-json/wp/v2/users/me":
                if not self._authed():
                    return self._json(401, {"code": "rest_not_logged_in"})
                return self._json(200, {"id": 1, "name": "tester",
                                        "capabilities": {"edit_posts": True, "edit_pages": True}})
            if path == "/wp-json/wp/v2/types":
                return self._json(200, {
                    "post": {"slug": "post", "rest_base": "posts", "rest_namespace": "wp/v2"},
                    "page": {"slug": "page", "rest_base": "pages", "rest_namespace": "wp/v2"},
                })
            m = re.match(r"^/wp-json/wp/v2/(posts|pages)$", path)
            if m:
                slug = (q.get("slug") or [""])[0]
                base = m.group(1)
                items = [o for o in state.objects.values()
                         if o["rest_base"] == base and (not slug or o["slug"] == slug)]
                return self._json(200, items)
            m = re.match(r"^/wp-json/wp/v2/(posts|pages)/(\d+)$", path)
            if m:
                oid = int(m.group(2))
                obj = state.objects.get(oid)
                return self._json(200, obj) if obj else self._json(404, {"code": "rest_post_invalid_id"})
            if path == "/wp-json/wp/v2/media":
                search = (q.get("search") or [""])[0].lower()
                items = [mm for mm in state.media.values()
                         if search in mm["title"].lower() or search in mm["source_url"].lower()]
                return self._json(200, items or list(state.media.values()))
            m = re.match(r"^/wp-json/wp/v2/media/(\d+)$", path)
            if m:
                mm = state.media.get(int(m.group(1)))
                return self._json(200, mm) if mm else self._json(404, {"code": "rest_post_invalid_id"})
            if path == "/wp-json/wp/v2/search":
                return self._json(200, [])
            return self._json(404, {"code": "rest_no_route"})

        def do_POST(self):
            u = urlsplit(self.path)
            path = u.path
            if not self._authed():
                return self._json(401, {"code": "rest_not_logged_in"})
            body = self._body_json()

            m = re.match(r"^/wp-json/wp/v2/(posts|pages)/(\d+)$", path)
            if m:
                oid = int(m.group(2))
                obj = state.objects.get(oid)
                if not obj:
                    return self._json(404, {"code": "rest_post_invalid_id"})
                meta = body.get("meta") or {}
                # De bridge staat schrijven van deze protected meta toe; zonder bridge weigert WP.
                if meta and not state.with_bridge:
                    return self._json(200, obj)  # WP negeert protected meta stil → geen wijziging
                for k, v in meta.items():
                    obj.setdefault("meta", {})[k] = v
                state.writes.append((path, oid, meta))
                return self._json(200, obj)

            m = re.match(r"^/wp-json/wp/v2/media/(\d+)$", path)
            if m:
                mid = int(m.group(1))
                mm = state.media.get(mid)
                if not mm:
                    return self._json(404, {"code": "rest_post_invalid_id"})
                if "alt_text" in body:
                    mm["alt_text"] = body["alt_text"]
                    state.writes.append((path, mid, {"alt_text": body["alt_text"]}))
                return self._json(200, mm)

            return self._json(404, {"code": "rest_no_route"})

    return _Server(Handler)
