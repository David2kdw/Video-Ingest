"""Bounded decoding and low-cost contact sheets."""

import io
import json
import sys

from PIL import Image, ImageDraw, ImageFont, ImageOps

from server.errors import IngestError
from server.processing.process import run_process


def sample(settings, video, directory, start, end, mode, cancelled, **extra):
    req = {
        "directory": str(directory),
        "source": str(video),
        "start": start,
        "end": end,
        "mode": mode,
        "count": settings.overview_frames,
        **extra,
    }
    result = run_process(
        [sys.executable, "-m", "server.processing.visual_worker"],
        timeout=min(settings.job_timeout_seconds, 25 if mode == "precise" else 180),
        input_data=json.dumps(req).encode(),
        cancelled=cancelled,
        stage="sampling",
        max_file_bytes=settings.max_disk_bytes,
    )
    frames = []
    for item in json.loads(result):
        item["path"] = directory / item.pop("file")
        frames.append(item)
    if not frames:
        raise IngestError("MEDIA_UNAVAILABLE", "No frames at the requested timestamps.")
    return frames


def sheet(frames):
    # Each tile has a separate, unobscured caption strip.
    width, height = 384, 216
    canvas = Image.new("RGB", (3 * width, ((len(frames) + 2) // 3) * (height + 28)), "#101622")
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(size=19)
    times = []
    for i, (item, path) in enumerate(frames):
        ms = item["timestamp_ms"]
        times.append(ms)
        x, y = (i % 3) * width, (i // 3) * (height + 28)
        with Image.open(path) as raw:
            picture = ImageOps.contain(raw, (width - 2, height))
            canvas.paste(picture, (x + (width - picture.width) // 2, y + (height - picture.height) // 2))
        draw.text(
            (x + 9, y + height + 2),
            f"{ms // 60000:02d}:{ms // 1000 % 60:02d}.{ms % 1000:03d}",
            fill="white",
            font=font,
        )
    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=87)
    return (
        {
            "timestamp_ms": times[0],
            "tile_timestamps_ms": times,
            "columns": 3,
            "selection_reason": "contact_sheet_row_major",
        },
        buf.getvalue(),
    )
