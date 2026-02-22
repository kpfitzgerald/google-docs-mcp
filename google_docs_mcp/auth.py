"""OAuth credential loading and Google API service construction."""

import json
import sys
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

CONFIG_DIR = Path.home() / ".config" / "google-docs-mcp"
CREDENTIALS_FILE = CONFIG_DIR / "credentials.json"
TOKEN_FILE = CONFIG_DIR / "token.json"

SCOPES = [
    "https://www.googleapis.com/auth/documents",
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/drive.file",
]


def _load_credentials() -> Credentials:
    """Load OAuth credentials from token.json, refreshing if expired."""
    if not TOKEN_FILE.exists():
        raise FileNotFoundError(
            f"Token file not found at {TOKEN_FILE}. "
            "Run OAuth flow first to generate token.json."
        )

    token_data = json.loads(TOKEN_FILE.read_text())

    # Read client_id/client_secret from credentials.json for refresh
    client_id = None
    client_secret = None
    if CREDENTIALS_FILE.exists():
        cred_data = json.loads(CREDENTIALS_FILE.read_text())
        installed = cred_data.get("installed", {})
        client_id = installed.get("client_id")
        client_secret = installed.get("client_secret")

    creds = Credentials(
        token=token_data.get("access_token"),
        refresh_token=token_data.get("refresh_token"),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=SCOPES,
    )

    if creds.expired and creds.refresh_token:
        print("[google-docs-mcp] Refreshing expired access token...", file=sys.stderr)
        creds.refresh(Request())
        # Save refreshed token
        _save_token(creds)
        print("[google-docs-mcp] Token refreshed successfully.", file=sys.stderr)

    return creds


def _save_token(creds: Credentials) -> None:
    """Persist refreshed token data back to token.json."""
    token_data = {
        "access_token": creds.token,
        "refresh_token": creds.refresh_token,
        "scope": " ".join(creds.scopes or SCOPES),
        "token_type": "Bearer",
    }
    TOKEN_FILE.write_text(json.dumps(token_data, indent=2))


def get_services():
    """Build and return (docs_service, drive_service) using OAuth credentials."""
    creds = _load_credentials()
    docs_service = build("docs", "v1", credentials=creds)
    drive_service = build("drive", "v3", credentials=creds)
    return docs_service, drive_service
