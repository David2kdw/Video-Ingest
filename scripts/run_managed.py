"""The tunnel only runs this fixed stdio target, with no inherited credentials."""

import json
import os
import sys
from pathlib import Path

os.environ.pop("CONTROL_PLANE_API_KEY", None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

if __name__ == "__main__":
    from server.main import main
    from server.vault import home

    prefs = home() / "options.json"
    options = json.loads(prefs.read_text()) if prefs.exists() else {}
    mode = options.get("mode", "float16")
    os.environ.update(
        VIDEO_INGEST_DATA_DIR=str(ROOT / ".runtime/live"),
        VIDEO_INGEST_MANAGED="1",
        VIDEO_INGEST_ALLOW_ASR="1",
        VIDEO_INGEST_DEVICE="cpu" if mode == "int8" else "cuda",
        VIDEO_INGEST_COMPUTE=mode,
        VIDEO_INGEST_INBOX="1" if options.get("inbox") else "0",
        VIDEO_INGEST_COOKIES="1" if options.get("cookies") else "0",
    )
    main()
