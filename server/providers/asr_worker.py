from __future__ import annotations

import json
import os
import socket
import sys

from server.errors import IngestError


def perform(payload, cache=None, progress=None):
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_DATASETS_OFFLINE="1")

    def deny_network(*args, **kwargs):
        raise IngestError("UNSAFE_URL", "Local transcription may not access the network.", "transcribing")

    socket.socket.connect = deny_network
    socket.socket.connect_ex = deny_network
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise IngestError(
            "ASR_UNAVAILABLE",
            "The optional local ASR dependency is not installed.",
            "transcribing",
            next_action="configure_local_asr",
        ) from exc
    device = payload.get("device", "cpu")
    compute = payload.get("compute", "int8")
    model = cache.get("model") if cache is not None else None
    if model is None:
        model = WhisperModel(
            payload["model"],
            device=device,
            compute_type=compute,
            cpu_threads=6,
            num_workers=1,
            local_files_only=True,
        )
        if cache is not None:
            cache["model"] = model
    language = payload["language"]
    if language:
        language = language.lower().replace("_", "-").split("-")[0]
        if language not in model.supported_languages:
            raise IngestError(
                "LANGUAGE_UNSUPPORTED",
                "The provisioned ASR model does not support this language.",
                "transcribing",
                next_action="configure_suitable_local_model",
            )
    segments, info = model.transcribe(
        payload["audio_path"],
        language=language,
        beam_size=5,
        vad_filter=True,
        condition_on_previous_text=False,
        vad_parameters={"min_silence_duration_ms": 650},
    )
    offset = payload["offset_ms"]
    result = []
    for index, segment in enumerate(segments):
        if not segment.text.strip():
            continue
        if progress:
            progress(round(segment.end * 1000) + offset)
        result.append(
            {
                "segment_id": f"asr_{index:06d}",
                "start_ms": round(segment.start * 1000) + offset,
                "end_ms": round(segment.end * 1000) + offset,
                "text": segment.text.strip(),
                "language": info.language,
                "provenance": "asr",
                "artifact_id": "",
            }
        )
    return {"segments": result, "device": device, "compute": compute}


def main():
    cache = {}

    def progress(ms):
        print(json.dumps({"position": ms}), flush=True)

    for line in sys.stdin.buffer:
        try:
            result = perform(json.loads(line), cache, progress)
        except IngestError as exc:
            result = {"error": exc.as_dict()}
        except Exception:  # noqa: BLE001 - keep decoder paths and model errors private
            result = {
                "error": IngestError(
                    "ASR_FAILED", "Local inference failed.", "transcribing", next_action="check_local_model"
                ).as_dict()
            }
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
