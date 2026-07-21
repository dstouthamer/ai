"""Dunne wrapper om de officiële Google Ads-client.

`google-ads` wordt lazy geïmporteerd zodat de rest van deze repo (en de
tests) werkt zonder dat het pakket geïnstalleerd is.
"""
from __future__ import annotations

from typing import Any, Iterator

from .config import env_credentials_present, find_config_path

INSTALL_HINT = (
    "Het pakket 'google-ads' is niet geïnstalleerd. "
    'Installeer de API-ondersteuning met: pip install -e ".[ads]"'
)
CONFIG_HINT = (
    "Geen credentials gevonden. Maak een google-ads.yaml aan met "
    "'google-ads-team setup' (zie docs/GOOGLE-ADS-API.md), of zet de "
    "GOOGLE_ADS_* omgevingsvariabelen."
)


class AdsError(RuntimeError):
    """Nette foutmelding voor de CLI (configuratie- of API-problemen)."""


class AdsClient:
    """Verbinding met één Google Ads-account (customer)."""

    def __init__(self, client: Any, customer_id: str):
        self.client = client
        self.customer_id = customer_id

    # -- constructie ---------------------------------------------------

    @classmethod
    def connect(cls, customer_id: str, config_path: str | None = None) -> "AdsClient":
        """Maakt een client vanaf google-ads.yaml of omgevingsvariabelen."""
        try:
            from google.ads.googleads.client import GoogleAdsClient
        except ImportError as exc:
            raise AdsError(f"{INSTALL_HINT} (detail: {exc})") from exc

        path = find_config_path(config_path)
        try:
            if path is not None:
                client = GoogleAdsClient.load_from_storage(str(path))
            elif env_credentials_present():
                client = GoogleAdsClient.load_from_env()
            else:
                raise AdsError(CONFIG_HINT)
        except AdsError:
            raise
        except Exception as exc:
            raise AdsError(f"Credentials laden mislukte: {exc}") from exc
        return cls(client, customer_id)

    # -- lezen ----------------------------------------------------------

    def search(self, query: str) -> Iterator[Any]:
        """Voert een GAQL-query uit en levert de rijen (gestreamd)."""
        service = self.client.get_service("GoogleAdsService")
        try:
            for batch in service.search_stream(customer_id=self.customer_id, query=query):
                for row in batch.results:
                    yield row
        except Exception as exc:
            raise AdsError(_friendly_api_error(exc)) from exc

    def search_one(self, query: str) -> Any | None:
        """Als `search`, maar retourneert alleen de eerste rij (of None)."""
        for row in self.search(query):
            return row
        return None

    # -- schrijven -------------------------------------------------------

    def service(self, name: str) -> Any:
        return self.client.get_service(name)

    def get_type(self, name: str) -> Any:
        return self.client.get_type(name)

    def enum(self, enum_name: str, value: str) -> Any:
        """Bijv. enum('KeywordMatchTypeEnum', 'PHRASE')."""
        return getattr(getattr(self.client.enums, enum_name), value)


def _friendly_api_error(exc: Exception) -> str:
    """Vertaalt een GoogleAdsException naar een leesbare Nederlandse melding."""
    failure = getattr(exc, "failure", None)
    if failure is not None:
        details = "; ".join(
            getattr(err, "message", str(err)) for err in getattr(failure, "errors", [])
        )
        request_id = getattr(exc, "request_id", "")
        suffix = f" (request-id {request_id})" if request_id else ""
        return f"Google Ads API-fout: {details or exc}{suffix}"
    return f"Google Ads API-fout: {exc}"
