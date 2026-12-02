"""Secret lookup, in this order:
  1. an environment variable (FS_<NAME> or <NAME>);
  2. a file named by FS_<NAME>_FILE (the Docker/Kubernetes secrets convention: the secret never sits in the
     process environment or in compose files);
  3. Windows Credential Manager (via keyring).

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
    secret_file = os.environ.get(f"FS_{name}_FILE")
    if secret_file:
        try:
            with open(secret_file, encoding="utf-8") as fh:
                return fh.read().strip() or None
        except OSError as exc:      # a configured-but-unreadable secret must be loud, not silently ignored
            raise RuntimeError(f"cannot read the file named by FS_{name}_FILE ({exc.strerror})") from None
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
