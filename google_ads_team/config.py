"""Configuratie en credentials voor de Google Ads API.

De officiële client leest een `google-ads.yaml` of `GOOGLE_ADS_*`
omgevingsvariabelen. Deze module zoekt het configuratiebestand op de
gebruikelijke plekken en levert een template plus OAuth-hulp voor `setup`.
"""
from __future__ import annotations

import os
from pathlib import Path

CONFIG_ENV_VAR = "GOOGLE_ADS_CONFIGURATION_FILE_PATH"
CUSTOMER_ENV_VAR = "GOOGLE_ADS_CUSTOMER_ID"
OAUTH_SCOPE = "https://www.googleapis.com/auth/adwords"

YAML_TEMPLATE = """\
# google-ads.yaml — credentials voor de Google Ads API.
# Zie docs/GOOGLE-ADS-API.md voor hoe je aan elke waarde komt.
# BEWAAR DIT BESTAND VEILIG en commit het nooit (staat in .gitignore).

developer_token: "VUL_IN"        # via je manageraccount (MCC) → API-centrum
client_id: "VUL_IN"              # OAuth-client (type Desktop) in Google Cloud Console
client_secret: "VUL_IN"
refresh_token: "VUL_IN"          # genereer met: google-ads-team setup --oauth
# login_customer_id: "1234567890"  # alleen bij toegang via een manageraccount (MCC), zonder streepjes
use_proto_plus: true
"""


def find_config_path(explicit: str | None = None) -> Path | None:
    """Zoekt het configuratiebestand: --config → env-var → ./ → home-map."""
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    env = os.environ.get(CONFIG_ENV_VAR)
    if env:
        candidates.append(Path(env))
    candidates.append(Path.cwd() / "google-ads.yaml")
    candidates.append(Path.home() / "google-ads.yaml")
    for path in candidates:
        if path.is_file():
            return path
    return None


def env_credentials_present() -> bool:
    """True als de essentiële GOOGLE_ADS_* omgevingsvariabelen zijn gezet."""
    required = ("GOOGLE_ADS_DEVELOPER_TOKEN", "GOOGLE_ADS_CLIENT_ID",
                "GOOGLE_ADS_CLIENT_SECRET", "GOOGLE_ADS_REFRESH_TOKEN")
    return all(os.environ.get(k) for k in required)


def resolve_customer_id(explicit: str | None = None) -> str | None:
    """Klant-ID uit --customer of de omgevingsvariabele, genormaliseerd."""
    from .models import normalize_customer_id

    raw = explicit or os.environ.get(CUSTOMER_ENV_VAR)
    if not raw:
        return None
    normalized = normalize_customer_id(raw)
    return normalized or None


def write_template(path: Path, overwrite: bool = False) -> bool:
    """Schrijft het yaml-template; False als het bestand al bestond."""
    if path.exists() and not overwrite:
        return False
    path.write_text(YAML_TEMPLATE, encoding="utf-8")
    return True


def run_oauth_flow(client_id: str, client_secret: str) -> str:
    """Doorloopt de OAuth-flow (Desktop-app) en retourneert de refresh token.

    Vereist `google-auth-oauthlib` (wordt met `pip install -e ".[ads]"`
    meegeïnstalleerd als afhankelijkheid van google-ads).
    """
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError as exc:  # pragma: no cover - afhankelijk van installatie
        raise RuntimeError(
            "google-auth-oauthlib is niet geïnstalleerd. "
            'Installeer de API-ondersteuning met: pip install -e ".[ads]"'
        ) from exc

    flow = InstalledAppFlow.from_client_config(
        {
            "installed": {
                "client_id": client_id,
                "client_secret": client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        },
        scopes=[OAUTH_SCOPE],
    )
    credentials = flow.run_local_server(port=0, open_browser=True)
    if not credentials.refresh_token:  # pragma: no cover - afhankelijk van Google
        raise RuntimeError(
            "Google gaf geen refresh token terug. Trek de toegang van de app in "
            "via https://myaccount.google.com/permissions en probeer opnieuw."
        )
    return credentials.refresh_token
