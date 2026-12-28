"""Windows user-scoped secrets. No command line or plaintext configuration."""

import getpass
import os
import re
import sys
import tempfile
from pathlib import Path


def home():
    return Path(os.environ["LOCALAPPDATA"]) / "VideoIngest"


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    Path(f.name).replace(path)


def protect(name, value):
    import win32crypt

    blob = win32crypt.CryptProtectData(value.encode(), "VideoIngest", b"VideoIngest/v1", None, None, 1)
    atomic(home() / (name + ".dpapi"), blob)


def reveal(name):
    import win32crypt

    blob = (home() / (name + ".dpapi")).read_bytes()
    return win32crypt.CryptUnprotectData(blob, b"VideoIngest/v1", None, None, 1)[1].decode()


def set_id(tunnel):
    if not re.fullmatch(r"tunnel_(?:[a-z0-9]{4}_)?[a-z0-9]{32}", tunnel):
        raise ValueError("Invalid Tunnel ID")
    atomic(home() / "tunnel.id", tunnel.encode())


def set_key(key):
    if not re.fullmatch(r"[!-~]{20,1000}", key):
        raise ValueError("Invalid key format")
    protect("runtime", key)


if __name__ == "__main__":
    if not sys.stdin.isatty():
        sys.exit("Use an interactive Windows terminal.")
    tunnel = home() / "tunnel.id"
    if not tunnel.exists():
        set_id(input("Video-Ingest Tunnel ID: ").strip())
    print("Video-Ingest Tunnel:", tunnel.read_text())
    set_key(getpass.getpass("Restricted key (hidden): ").strip())
    print("Saved with Windows DPAPI for the current user.")
