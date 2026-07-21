"""Configuratie en credentials voor de Google Ads API.

De officiële client leest een `google-ads.yaml` of `GOOGLE_ADS_*`
omgevingsvariabelen. Deze module zoekt het configuratiebestand op de
gebruikelijke plekken en levert een template plus OAuth-hulp voor `setup`.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlsplit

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


def update_yaml_values(path: Path, values: dict[str, str]) -> bool:
    """Vult/vervangt top-level waarden in google-ads.yaml; False als het bestand ontbreekt.

    Werkt op het template-formaat (één `key: waarde` per regel) en vervangt ook
    uitgecommentarieerde regels voor dezelfde sleutel.
    """
    if not path.is_file():
        return False
    text = path.read_text(encoding="utf-8")
    for key, value in values.items():
        line = f'{key}: "{value}"'
        pattern = rf"(?m)^\s*#?\s*{re.escape(key)}:.*$"
        if re.search(pattern, text):
            text = re.sub(pattern, line, text, count=1)
        else:
            text = text.rstrip("\n") + f"\n{line}\n"
    path.write_text(text, encoding="utf-8")
    return True


def extract_auth_code(pasted: str) -> str:
    """Haalt de OAuth-code uit een geplakte redirect-URL; kale codes blijven intact."""
    text = pasted.strip().strip("'\"")
    if "code=" in text:
        query = urlsplit(text).query or text.split("?", 1)[-1]
        params = parse_qs(query)
        if params.get("code"):
            return params["code"][0]
    return text


def _client_config(client_id: str, client_secret: str) -> dict:
    return {
        "installed": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    }


def run_oauth_flow_manual(
    client_id: str,
    client_secret: str,
    ask: Callable[[str], str] = input,
    out: Callable[[str], None] = print,
) -> str:
    """OAuth zonder lokale browser (voor headless/remote omgevingen).

    Print de inlog-URL; de gebruiker logt zelf in en plakt de redirect-URL
    (of alleen de code) terug. Retourneert de refresh token.
    """
    try:
        from google_auth_oauthlib.flow import Flow
    except ImportError as exc:  # pragma: no cover - afhankelijk van installatie
        raise RuntimeError(
            "google-auth-oauthlib is niet geïnstalleerd. "
            'Installeer de API-ondersteuning met: pip install -e ".[ads]"'
        ) from exc

    flow = Flow.from_client_config(
        _client_config(client_id, client_secret),
        scopes=[OAUTH_SCOPE],
        redirect_uri="http://localhost",
    )
    url, _ = flow.authorization_url(access_type="offline", prompt="consent")
    out("\nOpen deze URL in je browser en log in met het Google-account dat")
    out("toegang heeft tot je Ads-account:\n")
    out(url)
    out("\nNa het inloggen stuurt Google je door naar http://localhost/… —")
    out("die pagina laadt NIET, dat hoort zo. Kopieer de volledige URL uit de adresbalk.")
    pasted = ask("\nPlak hier die URL (of alleen de code): ")
    flow.fetch_token(code=extract_auth_code(pasted))
    token = flow.credentials.refresh_token
    if not token:
        raise RuntimeError(
            "Google gaf geen refresh token terug. Trek de toegang van de app in "
            "via https://myaccount.google.com/permissions en probeer opnieuw."
        )
    return token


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
        _client_config(client_id, client_secret), scopes=[OAUTH_SCOPE]
    )
    credentials = flow.run_local_server(port=0, open_browser=True)
    if not credentials.refresh_token:  # pragma: no cover - afhankelijk van Google
        raise RuntimeError(
            "Google gaf geen refresh token terug. Trek de toegang van de app in "
            "via https://myaccount.google.com/permissions en probeer opnieuw."
        )
    return credentials.refresh_token
