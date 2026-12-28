"""Decode in an isolated worker. All reported times come from stream presentation timestamps."""

import json
import sys
from collections import deque
from pathlib import Path

import av
from PIL import Image, ImageChops, ImageStat

from server.processing.media import SAFE_FORMATS
from server.processing.process import workspace_path


def samples(container, stream, opts):
    origin = container.start_time or 0
    start, end = opts["start"], opts["end"]
    mode = opts["mode"]

    def decoded(target):
        container.seek(max(0, origin + target * 1000), backward=True)
        for frame in container.decode(stream):
            if frame.pts is not None:
                yield round(frame.pts * frame.time_base * 1000 - origin / 1000), frame

    if mode == "precise":
        radius = opts["radius"]
        before = deque(maxlen=radius + 1)
        after = []
        for ms, frame in decoded(max(0, start - 1000)):
            if ms <= start:
                if ms >= 0:
                    before.append((ms, frame))
            else:
                after.append((ms, frame))
                if len(after) > radius:
                    break
        # Select the displayed frame (at or before t), plus actual neighbours.
        for ms, frame in list(before) + after[: radius if before else radius + 1]:
            yield ms, frame, "adjacent_pts" if before and ms != before[-1][0] else "displayed_pts"
        return
    if mode == "overview":
        previous = -1
        for i in range(opts["count"]):
            target = start + (end - start) * i // opts["count"]
            for ms, frame in decoded(target):
                if ms >= end:
                    break
                if ms >= target:
                    if ms > previous:
                        yield ms, frame, "timeline_overview"
                        previous = ms
                    break
        return
    next_sample = start
    last = None
    thumb = None
    for ms, frame in decoded(start):
        if ms >= end:
            break
        if ms < next_sample:
            continue
        if mode == "detail":
            yield ms, frame, "detail_2fps"
            next_sample += 500 * ((ms - next_sample) // 500 + 1)
            continue
        next_sample = ms + 100
        current = frame.reformat(width=96, height=54, format="rgb24").to_image()
        if thumb is None:
            reason = "first"
        else:
            diff = ImageChops.difference(thumb, current)
            delta = sum(ImageStat.Stat(diff).mean) / 3
            lower = sum(ImageStat.Stat(diff.crop((0, 39, 96, 54))).mean) / 3
            if ms - last >= 5000:
                reason = "maximum_gap"
            elif delta > 32 and ms - last >= 200:
                reason = "scene_change"
            elif ms - last >= 1000 and (delta > 9 or lower > 7):
                reason = "visual_change"
            else:
                continue
        yield ms, frame, reason
        last, thumb = ms, current


def run(opts):
    directory = workspace_path(Path(opts["directory"]))
    directory.mkdir(exist_ok=True, parents=True)
    source = workspace_path(Path(opts["source"]), exists=True)
    result = []
    with av.open(str(source), options={"format_whitelist": SAFE_FORMATS, "protocol_whitelist": "file"}) as c:
        stream = c.streams.video[0]
        stream.thread_count = 3
        for ms, frame, reason in samples(c, stream, opts):
            picture = frame.to_image()
            w, h = picture.size
            if crop := opts.get("crop"):
                x, y, cw, ch = crop
                picture = picture.crop(
                    (
                        int(x * w),
                        int(y * h),
                        min(w, int((x + cw) * w + 0.99)),
                        min(h, int((y + ch) * h + 0.99)),
                    )
                )
            cap = {"overview": 768, "normal": 960, "detail": 1600, "precise": 3840}[opts["mode"]]
            scale = min(opts.get("zoom", 1), cap / max(picture.size))
            if scale != 1:
                picture = picture.resize(
                    tuple(max(1, round(scale * d)) for d in picture.size), Image.Resampling.LANCZOS
                )
            name = f"pts-{len(result)}.jpg"
            picture.save(directory / name, quality=95 if opts["mode"] == "precise" else 86)
            result.append(
                {
                    "file": name,
                    "timestamp_ms": ms,
                    "width": picture.width,
                    "height": picture.height,
                    "selection_reason": reason,
                }
            )
    return result


if __name__ == "__main__":
    print(json.dumps(run(json.load(sys.stdin))))
