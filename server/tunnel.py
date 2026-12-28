"""Windows control plane. Only the verified tunnel-client receives the runtime key."""

import hashlib
import json
import os
import re
import subprocess

import httpx

from server.config import PROJECT_ROOT as ROOT
from server.vault import atomic, home, reveal

CLIENT = ROOT / ".tools/tunnel-client.exe"
SHA = "c1a06b0ee0f6f5c50eef66069d97a1936188420717f20f9461e39d5f127932a4"


def launch_args(action, target="managed"):
    with CLIENT.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA:
            raise ValueError("Reinstall tunnel-client")
    folder = home()
    tunnel = (folder / "tunnel.id").read_text().strip()
    profile = folder / f"{action}.yaml"
    python = ROOT / ".venv/Scripts/python.exe"
    launcher = ROOT / "scripts" / f"run_{target}.py"
    config = {
        "config_version": 1,
        "control_plane": {
            "base_url": "https://api.openai.com",
            "tunnel_id": tunnel,
            "api_key": "env:CONTROL_PLANE_API_KEY",
        },
        "health": {"listen_addr": "127.0.0.1:0", "url_file": str(folder / f"{action}.url")},
        "log": {"level": "info", "format": "json"},
        "mcp": {
            "stdio_send_initialized_notification": True,
            "commands": [{"channel": "main", "command": f'"{python.as_posix()}" "{launcher.as_posix()}"'}],
        },
    }
    atomic(profile, json.dumps(config).encode())
    env = {
        k: v
        for k, v in os.environ.items()
        if k in {"PATH", "SYSTEMROOT", "WINDIR", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "TEMP", "TMP"}
    }
    env.update(CONTROL_PLANE_API_KEY=reveal("runtime"), PYTHONUTF8="1")
    return {
        "args": [str(CLIENT), action, "--profile-file", str(profile)],
        "env": env,
        "cwd": ROOT,
        "stdin": subprocess.DEVNULL,
        "creationflags": subprocess.CREATE_NO_WINDOW,
    }


def doctor(target="managed"):
    options = launch_args("doctor", target)
    options["args"].append("--explain")
    result = subprocess.run(**options, capture_output=True, timeout=60, check=False)
    checks = re.findall(rb"^CHECK\s+(\w+)\s+(PASS|FAIL|SKIP)\b", result.stdout, re.MULTILINE)
    return {"ok": result.returncode == 0, "checks": {k.decode(): v.decode() for k, v in checks}}


def health():
    try:
        address = (home() / "run.url").read_text().strip()
        if not re.fullmatch(r"http://127\.0\.0\.1:\d+/?", address):
            return {}
        data = httpx.get(address.rstrip("/") + "/health?details=true", trust_env=False, timeout=1).json()
        return {
            "ready": data.get("ready") is True,
            "live": data.get("live") is True,
            "components": {
                k: v.get("status")
                for k, v in data.get("components", {}).items()
                if k in ("mcp", "control-plane", "poller")
            },
        }
    except (OSError, ValueError, httpx.HTTPError):
        return {}
