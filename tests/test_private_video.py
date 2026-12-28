import asyncio
import base64
import io
import json
import os
import socket
import subprocess
import time

import pytest
from PIL import Image

from server.adapters.platforms import normalize_url
from server.config import PROJECT_ROOT, Settings
from server.contracts.models import PrepareRequest, TimeRange
from server.errors import IngestError
from server.providers.asr import FasterWhisperASR
from server.security.network import resolve_public
from server.service import VideoService
from server.tools.mcp import build_server

BV = "BV" + "1" * 10
MODEL = PROJECT_ROOT / ".models/large-v3-turbo"


def test_share_and_parts():
    assert normalize_url(BV).source_id == BV
    link = f"https://www.bilibili.com/video/{BV}?p=3&t=60"
    assert normalize_url("【测试】 " + link).identity == f"bilibili:{BV}:3"
    assert normalize_url(link).focus_timestamp_ms == 60000
    with pytest.raises(IngestError):
        normalize_url("【测试】 " + link + " " + link)


def test_fake_dns_still_rejects_private(monkeypatch):
    import httpx

    monkeypatch.setenv("VIDEO_INGEST_DOH", "1")
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **kw: [(socket.AF_INET, 1, 6, "", ("198.18.1.1", 443))]
    )
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *a, **kw: httpx.Response(
            200, request=httpx.Request("GET", a[0]), json={"Answer": [{"type": 1, "data": "127.0.0.1"}]}
        ),
    )
    with pytest.raises(IngestError, match="permitted"):
        resolve_public("cdn.example", 443)


@pytest.fixture
def local(tmp_path):
    root = tmp_path / "inbox"
    root.mkdir()
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=blue:size=240x160:rate=10:duration=2",
            "-f",
            "lavfi",
            "-i",
            "color=red:size=240x160:rate=10:duration=2",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0",
            "-c:v",
            "libx264",
            str(root / "短片.mp4"),
        ],
        check=True,
    )
    s = VideoService(Settings(data_dir=tmp_path / "state", inbox=root, allow_asr=True), start_worker=False)
    try:
        yield s
    finally:
        s.close()


def test_local_authority(local, tmp_path):
    for bad in (
        "../短片.mp4",
        "C:\\a.mp4",
        "//share/x.mp4",
        "a.mp4:ads",
        "secret.yaml",
        "nul.mp4",
        "x/1.mp4",
    ):
        with pytest.raises(IngestError):
            local.resolve_video("owner", "local:" + bad)
    os.link(local.settings.inbox / "短片.mp4", tmp_path / "alias")
    with pytest.raises(IngestError):
        local.resolve_video("owner", "local:短片.mp4")


def test_local_scene_and_detail(local):
    a = local.resolve_video("x", "local:短片.mp4")
    aid = a["asset_id"]
    assert a["duration_ms"] == 4000 and "inbox" not in json.dumps(a)
    assert local.resolve_video("x", "local:短片.mp4")["asset_id"] == aid
    for mode in ("normal", "detail", "overview"):
        job = local.prepare_video("x", aid, PrepareRequest(need=["visual_index", "transcript"], quality=mode))
        local.run_once()
        result = local.get_job("x", job["job_id"])
        assert result["status"] == "partial" and result["errors"][0]["code"] == "NO_AUDIO"
        page, frames = local.inspect_segment("x", aid, TimeRange(end_ms=4000), mode)
        pts = page["coverage"]["visual_sampled_timestamps_ms"]
        if mode == "normal":
            assert pts == [0, 2000] and frames[1][0]["selection_reason"] == "scene_change"
        if mode == "detail":
            assert pts == list(range(0, 4000, 500)) and page["next_cursor"]
    _r, frames = local.get_frame("x", aid, 2049, 1, [0.25, 0.25, 0.5, 0.5], 2)
    assert [f["timestamp_ms"] for f, _ in frames] == [1900, 2000, 2100]
    assert Image.open(io.BytesIO(frames[1][1])).size == (240, 160)
    assert local.get_frame("x", aid, 2049, 1, [0.25, 0.25, 0.5, 0.5], 2)[0]["cache_hit"]
    for args in ((-1, 0, None), (4000, 0, None), (0, 3, None), (1, 0, [0, 0, 2, 1])):
        with pytest.raises(IngestError):
            local.get_frame("x", aid, *args)
    local.delete_asset("x", aid)
    assert (local.settings.inbox / "短片.mp4").exists()
    with pytest.raises(IngestError):
        local.get_frame("x", aid, 2049)


async def test_backend_blind_images_and_resources(local):
    app = build_server(local)
    result = await app.call_tool("probe_media", {"kind": "images"})
    meta = result.structuredContent
    truth = json.loads(
        (local.store.root / "probes" / meta["probe_id"] / "private_ground_truth.json").read_text()
    )["truth"]
    for key in ("digits", "colors", "words", "shapes"):
        assert all(val not in result.content[0].text for val in truth[key])
    assert all(not Image.open(io.BytesIO(base64.b64decode(b.data))).info for b in result.content[1:])
    video = await app.call_tool("probe_media", {"kind": "video"})
    assert (await app.read_resource(video.content[1].uri))[0].content[4:8] == b"ftyp"


def test_search_multilingual(local):
    aid = local.resolve_video("x", "local:短片.mp4")["asset_id"]
    path = local.store.asset_dir(aid) / "transcript.json"
    path.write_text(
        json.dumps(
            [
                {"text": t, "start_ms": i * 1000, "end_ms": i * 1000 + 200, "segment_id": str(i)}
                for i, t in enumerate(["明 天 Hello", "明天 hello", "明日 こんにちは"])
            ]
        )
    )
    local.store.add_artifact(
        "x",
        aid,
        "transcript",
        path,
        "application/json",
        {"language": "zh-CN", "processed_ranges_ms": [[0, 4000]]},
    )
    first = local.read_transcript("x", aid, query="明天HELLO", limit=1, language="zh")
    assert first["segments"][0]["start_ms"] == 0
    assert (
        local.read_transcript("x", aid, query="明天HELLO", cursor=first["next_cursor"])["segments"][0][
            "start_ms"
        ]
        == 1000
    )
    with pytest.raises(IngestError):
        local.read_transcript("x", aid, query="明日", cursor=first["next_cursor"])
    assert local.read_transcript("x", aid, query="こんにちは")["segments"][0]["start_ms"] == 2000


@pytest.mark.skipif(os.name != "nt", reason="Windows only")
def test_vault(tmp_path, monkeypatch):
    from server import vault

    monkeypatch.setattr(vault, "home", lambda: tmp_path)
    key = "test-value-" * 4
    vault.set_key(key)
    assert vault.reveal("runtime") == key
    assert key.encode() not in (tmp_path / "runtime.dpapi").read_bytes()
    assert vault.cookie_list("bilibili", "a=b")[0]["domain"] == ".bilibili.com"
    with pytest.raises(ValueError):
        vault.cookie_list("youtube", "a=b\r\nanother: test")


@pytest.mark.asr
@pytest.mark.skipif(
    os.name != "nt" or not (MODEL / "model.bin").exists(), reason="Windows speech fixtures and turbo required"
)
def test_real_multilingual_reuse_and_release(tmp_path):
    import win32com.client

    voice = win32com.client.Dispatch("SAPI.SpVoice")
    voices = {v.GetAttribute("Language"): v for v in voice.GetVoices()}
    if not {"804", "409"}.issubset(voices):
        pytest.skip("Install Simplified Chinese and English desktop speech voices")
    worker = FasterWhisperASR(Settings(allow_asr=True, asr_model_path=str(MODEL), asr_idle_seconds=1))
    try:
        for language, code, sentence, term in [
            ("zh", "804", "明天早上八点，我们一起去公园散步。", "公园"),
            (None, "409", "The purple triangle is beside the green square.", "green"),
        ]:
            path = tmp_path / (code + ".wav")
            stream = win32com.client.Dispatch("SAPI.SpFileStream")
            stream.Open(str(path), 3, False)
            voice.Voice = voices[code]
            voice.AudioOutputStream = stream
            voice.Speak(sentence)
            stream.Close()
            segments = worker.transcribe(path, language, 12000, lambda: False)
            assert term in "".join(s.text for s in segments).lower()
            assert segments[0].start_ms >= 12000 and segments[0].language == (language or "en")
            if language:
                pid = worker.process.pid
            else:
                assert pid == worker.process.pid
        time.sleep(1.2)
        worker.release_idle()
        assert worker.process is None
    finally:
        worker.close()


async def test_native_range_audio(local):
    root = local.settings.inbox
    await asyncio.to_thread(
        subprocess.run,
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(root / "短片.mp4"),
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=16000:cl=mono",
            "-shortest",
            "-t",
            "3",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            str(root / "mute.mp4"),
        ],
        check=True,
    )
    aid = local.resolve_video("private", "local:mute.mp4")["asset_id"]
    window = TimeRange(start_ms=500, end_ms=1500)
    local.prepare_video("private", aid, PrepareRequest(need=["audio"], time_range=window))
    local.run_once()
    result = await build_server(local).call_tool(
        "get_media", {"asset_id": aid, "kind": "audio", "time_range": window.model_dump()}
    )
    assert result.content[1].type == "audio" and base64.b64decode(result.content[1].data)[:4] == b"RIFF"
    assert result.structuredContent["artifact"]["source_offset_ms"] == 500
    assert not result.structuredContent["host_delivery"]["native_media_consumption_proven"]
