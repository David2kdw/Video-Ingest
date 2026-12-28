"""Pinned x64 Windows binaries and multilingual Whisper weights."""

import argparse
import hashlib
import shutil
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".tools"
TURBO = ROOT / ".models/large-v3-turbo"
REV = "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf"
PACKAGES = [
    (
        "openai/tunnel-client/releases/download/v0.0.23/tunnel-client-v0.0.23-windows-amd64.zip",
        "9a6916c05318ec1eca4caeb2b1706e6f888560476633784aa93b887519bc5e36",
        ["tunnel-client.exe"],
    ),
    (
        "GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-full_build.zip",
        "f9a83be8f97b8989a223a15e4af234accd0842bacf7c126af5a3aae759785e48",
        ["ffmpeg.exe", "ffprobe.exe"],
    ),
    (
        "denoland/deno/releases/download/v2.9.7/deno-x86_64-pc-windows-msvc.zip",
        "a0c3101b4158d1dfb7d6a78a7bf0f3de80c96bb423c152beec8beb22786f2238",
        ["deno.exe"],
    ),
]
MODEL = {
    "model.bin": "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da",
    "config.json": "b0253ea6c0d3bea6b1e19e91a02acfd3b53f4467362efcb5a3e6b16c9b3a9b7e",
    "preprocessor_config.json": "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711",
    "tokenizer.json": "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd",
    "vocabulary.json": "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1",
}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(url, path, expected):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and expected and digest(path) == expected:
        return
    temp = path.with_suffix(path.suffix + ".part")
    subprocess.run(
        [
            "curl.exe",
            "-q",
            "--fail",
            "-sSL",
            "--proto",
            "=https",
            "--retry",
            "3",
            "--max-time",
            "1800",
            "-C",
            "-",
            "-o",
            str(temp),
            url,
        ],
        check=True,
    )
    if expected and digest(temp) != expected:
        temp.unlink()
        raise ValueError(f"SHA256 mismatch: {path.name}")
    temp.replace(path)
    print(path.name, digest(path), flush=True)


def install(package):
    url, expected, names = package
    archive = TOOLS / Path(url).name
    fetch("https://github.com/" + url, archive, expected)
    with zipfile.ZipFile(archive) as z:
        for name in names:
            (member,) = [s for s in z.namelist() if Path(s).name == name]
            path = TOOLS / name
            temp = path.with_suffix(".pending")
            with z.open(member) as src, temp.open("wb") as dest:
                shutil.copyfileobj(src, dest)
            if path.exists() and digest(path) == digest(temp):
                temp.unlink()
            else:
                temp.replace(path)
            print(name, digest(path), flush=True)


def model():
    for name, expected in reversed(MODEL.items()):
        fetch(
            f"https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo/resolve/{REV}/{name}",
            TURBO / name,
            expected,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", action="store_true")
    args = parser.parse_args()
    if args.model:
        model()
    else:
        for package in PACKAGES:
            install(package)
