"""Run a real MCP stdio workflow. Writes private decoded JPEGs, no captions or secrets in reports."""

import argparse
import asyncio
import base64
import json
import os
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".runtime/live"
OUT = ROOT / ".tmp/evidence"


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="Authorized public video URL or BV number")
    parser.add_argument("--query", help="Optional transcript search phrase")
    parser.add_argument("--at-ms", type=int, help="Frame timestamp, defaults to the midpoint")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True, parents=True)
    env = {**os.environ, "VIDEO_INGEST_DATA_DIR": str(DATA), "VIDEO_INGEST_ALLOW_ASR": "1"}
    server = StdioServerParameters(
        command=sys.executable, args=[str(ROOT / "scripts/run_server.py")], env=env, cwd=str(ROOT)
    )
    async with stdio_client(server) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        report = {}

        async def call(name, tag=None, **kw):
            start = time.perf_counter()
            result = await session.call_tool(name, kw)
            meta = result.structuredContent
            if result.isError:
                raise RuntimeError(meta["error"]["code"] if meta else "MCP error")
            if tag:
                report[tag] = {
                    "seconds": round(time.perf_counter() - start, 3),
                    "bytes": len(result.model_dump_json().encode()),
                }
                if "frames" in meta:
                    report[tag]["ms"] = []
                    for i, frame in enumerate(meta["frames"]):
                        block = result.content[frame["image_content_index"]]
                        assert block.type == "image"
                        (OUT / f"{tag}-{i}.jpg").write_bytes(base64.b64decode(block.data, validate=True))
                        report[tag]["ms"].append(frame.get("tile_timestamps_ms", frame["timestamp_ms"]))
            return meta

        a = await call("resolve_video", "resolve", url=args.url)
        aid = a["asset_id"]
        duration = a["duration_ms"]
        if not duration:
            parser.error("Choose a video with a known duration")
        at = duration // 2 if args.at_ms is None else args.at_ms
        if not 0 <= at < duration:
            parser.error("--at-ms must be within the video")

        async def prepare(tag, **args):
            t = time.perf_counter()
            result = await call("prepare_video", asset_id=aid, **args)
            job = result
            while job["status"] in ["running", "queued"]:
                await asyncio.sleep(0.5)
                job = await call("get_job", job_id=job["job_id"])
            report[tag] = {
                "status": job["status"],
                "errors": [e["code"] for e in job["errors"]],
                "reused": result["reused"],
                "seconds": round(time.perf_counter() - t, 3),
            }
            print(tag, report[tag], flush=True)
            assert job["status"] == "succeeded"

        await prepare("transcript", need=["transcript"], language="zh")
        await prepare("video", need=["video"])
        if args.query:
            hits = await call("search_transcript", "find", asset_id=aid, query=args.query)
            report["matches"] = [s["start_ms"] for s in hits["segments"]]
            if hits["segments"]:
                await call("get_frame", "hit", asset_id=aid, timestamp_ms=hits["segments"][0]["start_ms"])
        for tag in ["precise", "repeat"]:
            r = await call("get_frame", tag, asset_id=aid, timestamp_ms=at, radius=1)
            report[tag]["cache_hit"] = r["cache_hit"]
        await call("get_frame", "crop", asset_id=aid, timestamp_ms=at, crop=[0, 0.65, 1, 0.35], zoom=2)
        window = {"start_ms": max(0, at - 5000), "end_ms": min(duration, at + 5000)}
        await prepare("normal", need=["visual_index"], quality="normal", time_range=window)
        await call("inspect_segment", "normal_view", asset_id=aid, time_range=window, quality="normal")
        await prepare("overview", need=["visual_index"])
        await prepare("overview_cached", need=["visual_index"])
        cursor = None
        for i in range(2):
            data = await call(
                "inspect_segment",
                f"overview{i}",
                asset_id=aid,
                time_range={"end_ms": a["duration_ms"]},
                contact_sheet=True,
                cursor=cursor,
            )
            cursor = data["next_cursor"]
            if not cursor:
                break
        j = await call(
            "prepare_video",
            asset_id=aid,
            need=["visual_index"],
            quality="normal",
            time_range={"start_ms": 0, "end_ms": min(duration, 120000)},
        )
        for _ in range(30):
            j = await call("get_job", job_id=j["job_id"])
            if j["stage"] == "sampling":
                break
            await asyncio.sleep(0.1)
        await asyncio.sleep(0.35)
        t = time.perf_counter()
        report["cancel"] = {"before": j["status"], "stage": j["stage"]}
        j = await call("cancel_job", job_id=j["job_id"])
        for _ in range(40):
            if j["status"] == "cancelled":
                break
            await asyncio.sleep(0.1)
            j = await call("get_job", job_id=j["job_id"])
        report["cancel"].update(after=j["status"], seconds=round(time.perf_counter() - t, 3))
        report["artifact_bytes"] = sum(
            f.stat().st_size for f in (DATA / "assets" / aid).rglob("*") if f.is_file()
        )
        report["usage"] = j["usage"]
        report["host"] = "local MCP stdio, no ChatGPT verification"
        (OUT / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8")
        print(report["cancel"])


if __name__ == "__main__":
    asyncio.run(main())
