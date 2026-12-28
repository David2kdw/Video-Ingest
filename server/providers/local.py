"""Explicit, flat operator inbox. Import a snapshot, never expose host paths."""

import hashlib
import mimetypes
import os
import re
from pathlib import Path

from server.contracts.models import VideoMetadata, VideoSource
from server.errors import IngestError


def resolve_local(service, owner, url, part):
    root = service.settings.inbox
    name = url[6:]
    if (
        not root
        or part not in (None, 1)
        or not re.fullmatch(r"[\w][\w. ()-]{0,180}\.(mp4|mkv|mov|webm|avi|m4v)", name, re.I)
        or re.fullmatch(r"(?i)(?:con|nul|aux|prn|com\d|lpt\d)\..*", name)
    ):
        raise IngestError("UNSAFE_PATH", "Use local:filename.mp4 in the enabled flat inbox.")
    file = root / name
    try:
        stat = file.stat()
        if (
            not file.is_file()
            or file.is_symlink()
            or file.resolve() != file.absolute()
            or stat.st_nlink != 1
            or not file.resolve().is_relative_to(root.resolve())
        ):
            raise OSError
    except OSError:
        raise IngestError("MEDIA_UNAVAILABLE", "No such regular inbox file.") from None
    if stat.st_size > min(service.settings.max_download_bytes, service.settings.max_disk_bytes):
        raise IngestError("LIMIT_EXCEEDED", "Local video exceeds configured size.")
    key = hashlib.sha256(str((file, stat.st_ino, stat.st_mtime_ns, stat.st_size)).encode()).hexdigest()
    source = VideoSource(platform="local", source_id=key, canonical_url="local:" + key)
    store = service.store
    with service._resolve_lock:
        cached = store.find_asset(owner, source.identity)
        if cached:
            return service.manifest(owner, cached["id"])
        store.check_asset_capacity(owner)
        # Do not parse until the snapshot is in private storage.
        from server.storage.store import new_id

        temp = store.root / (new_id("import") + file.suffix.lower())
        try:
            with file.open("rb") as src, temp.open("xb") as dst:
                if not os.path.samestat(os.fstat(src.fileno()), stat):
                    raise IngestError("UNSAFE_PATH", "Input changed during import.")
                remaining = stat.st_size
                while remaining:
                    chunk = src.read(min(remaining, 1024**2))
                    if not chunk:
                        raise IngestError("MEDIA_UNAVAILABLE", "Incomplete file.")
                    dst.write(chunk)
                    remaining -= len(chunk)
            store.check_disk()
            info = service.processor.probe(temp)
            if not info["width"] or not 0 < (info["duration_ms"] or 0) <= service.settings.max_duration_ms:
                raise IngestError("LIMIT_EXCEEDED", "Expected a finite video within duration limits.")
            asset = store.create_asset(
                owner, source, VideoMetadata(title=name, duration_ms=info["duration_ms"])
            )
            aid = asset["id"]
            try:
                directory = store.asset_dir(aid)
                directory.mkdir(parents=True)
                dest = temp.replace(directory / ("source" + temp.suffix))
                store.add_artifact(
                    owner,
                    aid,
                    "video",
                    dest,
                    mimetypes.guess_type(name)[0] or "video/mp4",
                    {"quality": "detail", "full_source": True, "source_offset_ms": 0, **info},
                )
            except Exception:
                service.delete_asset(owner, aid)
                raise
        finally:
            temp.unlink(missing_ok=True)
    return service.manifest(owner, aid)
