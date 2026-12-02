"""Secret lookup: environment variable first, then Windows Credential Manager (via keyring).

Secrets are only ever read server-side. Nothing here is serialised into API responses.
Store one with:  python -m app.secrets set EODHD_API_KEY
"""
from __future__ import annotations

import os
import sys

SERVICE = "fs-market-intelligence"


def get_secret(name: str) -> str | None:
    value = os.environ.get(f"FS_{name}") or os.environ.get(name)
    if value:
        return value
    try:
        import keyring

        return keyring.get_password(SERVICE, name)
    except Exception:  # noqa: BLE001 - keyring backend missing (e.g. Docker): env vars only
        return None


def set_secret(name: str, value: str) -> None:
    import keyring

    keyring.set_password(SERVICE, name, value)


if __name__ == "__main__":  # pragma: no cover
    import getpass

    if len(sys.argv) == 3 and sys.argv[1] == "set":
        set_secret(sys.argv[2], getpass.getpass(f"Value for {sys.argv[2]}: "))
        print("Stored in the OS credential store.")
    else:
        print("usage: python -m app.secrets set NAME")
