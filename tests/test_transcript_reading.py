import json
from pathlib import Path

import pytest
from PIL import Image

from server.config import Settings
from server.contracts.models import PrepareRequest, TimeRange, VideoMetadata, VideoSource
from server.errors import IngestError
from server.processing.transcript import timestamp
from server.service import VideoService
from server.tools.mcp import build_server


@pytest.fixture
def video(tmp_path):
    service = VideoService(Settings(data_dir=tmp_path / "state"), start_worker=False)
    source = VideoSource(
        platform="bilibili",
        canonical_url="https://www.bilibili.com/video/BV" + "1" * 10,
        source_id="BV" + "1" * 10,
    )
    asset = service.store.create_asset(
        "private", source, VideoMetadata(title="fixture", duration_ms=4_000_000)
    )
    directory = service.store.asset_dir(asset["id"])
    directory.mkdir(parents=True)
    try:
        yield service, asset["id"], directory
    finally:
        service.close()


def add_text(video, texts, *, language="zh", full=True, start=0):
    service, aid, directory = video
    path = directory / f"{language}-{start}.json"
    path.write_text(
        json.dumps(
            [
                {
                    "text": text,
                    "segment_id": str(i),
                    "start_ms": start + i * 1000,
                    "end_ms": start + i * 1000 + 500,
                    "language": language,
                    "provenance": "asr",
                    "artifact_id": "private-ref",
                }
                for i, text in enumerate(texts)
            ]
        ),
        encoding="utf8",
    )
    service.store.add_artifact(
        "private",
        aid,
        "transcript",
        path,
        "application/json",
        {
            "language": language,
            "full_source": full,
            "provenance": "asr",
            "processed_ranges_ms": [[start, 4_000_000 if full else start + 3000]],
        },
    )
    return path


async def test_whole_transcript_mcp_is_paged_and_single_copy(video):
    s, aid, _ = video
    cues = [f"示例{i}" for i in range(1030)]
    add_text(video, cues)
    app = build_server(s)
    args = {"asset_id": aid, "format": "compact"}
    received = []
    for count in (512, 512, 6):
        r = await app.call_tool("read_transcript", args)
        meta = r.structuredContent
        assert not r.isError and "segments" not in meta and "text" not in meta
        assert meta["segment_count"] == count and meta["total_segments"] == len(cues)
        assert meta["provenance"] == ["asr"]
        header, body = r.content[0].text.split("\n", 1)
        assert json.loads(header) == meta
        assert "source_locator" not in body and "private-ref" not in r.model_dump_json()
        received.extend(body.splitlines())
        args["cursor"] = meta["next_cursor"]
    assert args["cursor"] is None
    assert received == [f"[{timestamp(i * 1000)}] {text}" for i, text in enumerate(cues)]
    original = await app.call_tool("read_transcript", {"asset_id": aid})
    assert len(original.structuredContent["segments"]) == 24
    assert original.structuredContent["segments"][0]["source_locator"].startswith("https://")
    match = await app.call_tool("search_transcript", {"asset_id": aid, "query": "示例1029"})
    assert match.structuredContent["segments"][0]["end_ms"] == 1029500


def test_time_range_and_budget(video):
    s, aid, _ = video
    add_text(video, ["a" * 7000, "b" * 7000, "hello\n[00:01.000] second line"], start=3600001, full=False)
    page = s.read_transcript("private", aid, format="compact")
    assert page["text"] == "[01:00:00.001] " + "a" * 7000
    assert page["coverage"]["unprocessed_ranges_ms"] == [[0, 3600001], [3603001, 4000000]]
    tail = s.read_transcript("private", aid, format="compact", cursor=page["next_cursor"])
    assert tail["text"].endswith("[01:00:02.001] hello\n    [00:01.000] second line")
    assert tail["next_cursor"] is None
    with pytest.raises(IngestError, match="Cursor"):
        s.read_transcript(
            "private", aid, TimeRange(end_ms=1000), cursor=page["next_cursor"], format="compact"
        )
    for limit in [0, 513]:
        with pytest.raises(IngestError):
            s.read_transcript("private", aid, format="compact", limit=limit)
    quiet = s.read_transcript("private", aid, TimeRange(start_ms=3602700, end_ms=3603001), format="compact")
    assert not quiet["text"] and quiet["coverage"]["unprocessed_ranges_ms"] == []


def test_reuse_never_bypasses_authorization_or_missing_files(video, monkeypatch):
    s, aid, _ = video
    path = add_text(video, ["首句", "末句"])
    calls = []
    read = Path.read_bytes

    def counted(p):
        calls.append(p)
        return read(p)

    monkeypatch.setattr(Path, "read_bytes", counted)
    first = s.read_transcript("private", aid, limit=1)
    first["segments"][0]["text"] = "mutated"
    assert "首句" in s.read_transcript("private", aid, format="compact")["text"]
    assert s.read_transcript("private", aid, query="末句")["segments"][0]["text"] == "末句"
    assert calls == [path]
    with pytest.raises(IngestError):
        s.read_transcript("other", aid, format="compact")
    path.unlink()
    with pytest.raises(IngestError):
        s.read_transcript("private", aid, format="compact")


def test_cache_language_and_combined_preparation(video):
    s, aid, directory = video
    add_text(video, ["通读"])
    add_text(video, ["partial"], language="en", full=False)
    assert s.read_transcript("private", aid, format="compact")["language"] == "zh"
    assert s.read_transcript("private", aid, language="en", format="compact")["language"] == "en"
    path = directory / "index.json"
    frame = directory / "frame.jpg"
    Image.new("RGB", (160, 90), "teal").save(frame)
    fid = s.store.add_artifact("private", aid, "frame", frame, "image/jpeg", {"timestamp_ms": 0})["id"]
    path.write_text(json.dumps([fid]))
    s.store.add_artifact(
        "private",
        aid,
        "visual_index",
        path,
        "application/json",
        {"quality": "overview", "range_ms": [0, 4000000], "frame_artifact_ids": [fid]},
    )
    info = s.manifest("private", aid)["coverage"]
    assert info["overview_ready"] and info["full_transcript_languages"] == ["zh"]
    job = s.prepare_video("private", aid, PrepareRequest(need=["transcript", "visual_index"]))
    s.run_once()
    assert s.get_job("private", job["job_id"])["status"] == "succeeded"
    assert len(s.store.artifacts("private", aid, "visual_index")) == 1
