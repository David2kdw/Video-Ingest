"""Lossless page selection and timestamp display, with no semantic processing."""

from __future__ import annotations

import json
import threading
import time

from server.errors import IngestError

COMPACT_LIMIT = 512
COMPACT_CHARS = 12_000


def timestamp(ms: int) -> str:
    hours, rest = divmod(ms, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    seconds, millis = divmod(rest, 1000)
    prefix = f"{hours:02d}:" if hours else ""
    return f"{prefix}{minutes:02d}:{seconds:02d}.{millis:03d}"


def compact_page(segments, offset, limit, max_chars):
    """Count timestamps and separators too. Keep even a long cue intact within the operator limit."""
    lines = []
    used = 0
    for seg in segments[offset : offset + limit]:
        # Multi-line cues stay visibly subordinate to their actual source time.
        text = "\n    ".join(seg["text"].splitlines())
        line = f"[{timestamp(seg['start_ms'])}] {text}"
        size = len(line) + bool(lines)
        if used + size > min(max_chars, COMPACT_CHARS) and lines:
            break
        if len(seg["text"]) > max_chars:
            raise IngestError(
                "LIMIT_EXCEEDED", "A caption segment exceeds the response budget.", next_action="get_media"
            )
        lines.append(line)
        used += size
    return "\n".join(lines), len(lines)


class TranscriptCache:
    """Reuse a single sorted transcript across pages. Never cache authorization or returned page dicts."""

    def __init__(self):
        self._lock = threading.Lock()
        self._key = None
        self._rows = ()
        self._expires = 0

    def clear(self):
        with self._lock:
            self._key = None
            self._rows = ()

    def evict_expired(self):
        with self._lock:
            if self._key and time.time() >= self._expires:
                self._key, self._rows = None, ()

    def read(self, store, owner, asset, arts):
        with self._lock:
            paths = [store.artifact_path(owner, a["id"]) for a in arts]
            states = [p.stat() for p in paths]
            key = (
                owner,
                asset["id"],
                asset["revision"],
                tuple((a["id"], s.st_size, s.st_mtime_ns) for a, s in zip(arts, states, strict=True)),
            )
            if self._key == key:
                return self._rows
            unique = {}
            for path in paths:
                for segment in json.loads(path.read_bytes()):
                    unique[segment["segment_id"]] = segment
            rows = tuple(sorted(unique.values(), key=lambda s: (s["start_ms"], s["end_ms"], s["segment_id"])))
            if sum(s.st_size for s in states) <= 8 * 1024**2:
                self._key, self._rows = key, rows
                self._expires = asset["expires"]
            return rows
