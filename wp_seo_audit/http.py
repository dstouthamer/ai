"""Rate-gelimiteerde HTTP-client met retries, gedeeld door crawler en checks."""
from __future__ import annotations

import time
from typing import Optional
from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


class HttpClient:
    """Wrapper om requests.Session met per-host rate limiting.

    - Wacht minimaal `delay` seconden tussen twee requests naar dezelfde host.
    - Retries op verbindingsfouten en 429/502/503/504 (met backoff).
    - `get`/`head` geven nooit een exception door: bij een netwerkfout komt er
      None terug en staat de fout in `last_error`.
    """

    def __init__(self, user_agent: str, delay: float = 0.5, timeout: float = 15.0):
        self.delay = delay
        self.timeout = timeout
        self.last_error: str = ""
        self._last_request_at: dict[str, float] = {}
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "nl,en;q=0.8",
            }
        )
        retry = Retry(
            total=2,
            backoff_factor=1.0,
            status_forcelist=[429, 502, 503, 504],
            allowed_methods=["GET", "HEAD"],
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry, pool_connections=4, pool_maxsize=4)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)

    def _throttle(self, url: str) -> None:
        host = urlsplit(url).netloc.lower()
        last = self._last_request_at.get(host)
        if last is not None:
            wait = self.delay - (time.monotonic() - last)
            if wait > 0:
                time.sleep(wait)
        self._last_request_at[host] = time.monotonic()

    def get(
        self,
        url: str,
        allow_redirects: bool = True,
        max_bytes: int = 5 * 1024 * 1024,
        extra_headers: Optional[dict[str, str]] = None,
    ) -> Optional[requests.Response]:
        """GET met bodylimiet. Geeft None bij netwerkfout (zie last_error)."""
        self.last_error = ""
        self._throttle(url)
        try:
            resp = self.session.get(
                url,
                timeout=self.timeout,
                allow_redirects=allow_redirects,
                stream=True,
                headers=extra_headers,
            )
            # Lees de body begrensd in, zodat één gigantisch bestand de audit niet ophangt.
            content = b""
            for chunk in resp.iter_content(chunk_size=65536):
                content += chunk
                if len(content) >= max_bytes:
                    break
            resp._content = content  # maakt resp.text/resp.content bruikbaar
            return resp
        except requests.RequestException as e:
            self.last_error = f"{type(e).__name__}: {e}"
            return None

    def head(self, url: str, allow_redirects: bool = True) -> Optional[requests.Response]:
        """HEAD; valt terug op een lichte GET als de server HEAD niet ondersteunt (405/501)."""
        self.last_error = ""
        self._throttle(url)
        try:
            resp = self.session.head(url, timeout=self.timeout, allow_redirects=allow_redirects)
            if resp.status_code in (405, 501):
                return self.get(url, allow_redirects=allow_redirects, max_bytes=65536)
            return resp
        except requests.RequestException as e:
            self.last_error = f"{type(e).__name__}: {e}"
            return None

    def status_of(self, url: str, cache: dict[str, int]) -> int:
        """HTTP-status van een URL, met cache. 0 = netwerkfout."""
        if url in cache:
            return cache[url]
        resp = self.head(url)
        status = resp.status_code if resp is not None else 0
        cache[url] = status
        return status
