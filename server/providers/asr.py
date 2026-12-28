"""One offline inference subprocess per service, with cooperative deadlines and hard cancellation."""

import json
import os
import queue
import subprocess
import sys
import time
from pathlib import Path
from threading import Thread

from server.config import PROJECT_ROOT, Settings
from server.contracts.models import TranscriptSegment
from server.errors import IngestError
from server.processing.process import child_env, contain_windows, workspace_path


def _read_lines(pipe, events):
    try:
        for line in pipe:
            events.put(line)
    finally:
        events.put(None)


class FasterWhisperASR:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.process = self.job = self.position = None
        self.device = settings.asr_device
        self.compute = settings.asr_compute if self.device == "cuda" else "int8"
        self.last = time.monotonic()
        self.loads = 0

    def release_idle(self):
        if self.process and time.monotonic() - self.last >= self.settings.asr_idle_seconds:
            self.close()

    def close(self):
        process = self.process
        if process:
            if self.job:
                self.job.Close()
                self.job = None
            elif process.poll() is None:
                process.kill()
            process.wait(timeout=10)
            process.stdin.close()
            process.stdout.close()
            self.process = None

    def _start(self):
        env = child_env()
        if os.name == "nt":
            nvidia = Path(sys.prefix) / "Lib/site-packages/nvidia"
            env["PATH"] = os.pathsep.join(
                [str(nvidia / d / "bin") for d in ("cublas", "cudnn", "cuda_nvrtc")] + [env["PATH"]]
            )
        self.events = queue.Queue()
        self.process = subprocess.Popen(
            [sys.executable, "-m", "server.providers.asr_worker"],
            cwd=PROJECT_ROOT,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if os.name == "nt":
            self.job = contain_windows(self.process)
        Thread(target=_read_lines, args=(self.process.stdout, self.events), daemon=True).start()
        self.loads += 1

    def _infer(self, payload, cancelled, deadline):
        if cancelled():
            raise IngestError("CANCELLED","ASR cancelled.","transcribing")
        if not self.process or self.process.poll() is not None:
            self.close()
            self._start()
        payload.update(device=self.device, compute=self.compute)
        self.process.stdin.write(json.dumps(payload).encode() + b"\n")
        self.process.stdin.flush()
        while True:
            if cancelled():
                raise IngestError("CANCELLED", "ASR cancelled.", "transcribing")
            if time.monotonic() > deadline:
                raise IngestError("TASK_TIMEOUT", "ASR deadline reached.", "transcribing")
            try:
                line = self.events.get(timeout=0.15)
            except queue.Empty:
                continue
            if not line:
                raise IngestError("ASR_FAILED", "ASR process exited.", "transcribing")
            data = json.loads(line)
            if "position" in data:
                self.position = data["position"]
                continue
            if "error" in data:
                raise IngestError(**data["error"])
            return [TranscriptSegment.model_validate(item) for item in data["segments"]]

    def transcribe(self, audio_path, language, offset_ms, cancelled):
        if not self.settings.allow_asr or not self.settings.asr_model_path:
            raise IngestError("ASR_UNAVAILABLE", "Enable the local model.", "transcribing")
        model = workspace_path(Path(self.settings.asr_model_path))
        if not (model / "model.bin").is_file():
            raise IngestError("ASR_UNAVAILABLE", "Provision the offline model first.", "transcribing")
        payload = {
            "model": str(model),
            "audio_path": str(workspace_path(audio_path, exists=True)),
            "language": language,
            "offset_ms": offset_ms,
        }
        self.position = offset_ms
        deadline = time.monotonic() + self.settings.job_timeout_seconds
        try:
            while True:
                try:
                    return self._infer(payload, cancelled, deadline)
                except (IngestError, OSError, ValueError) as error:
                    self.close()
                    if isinstance(error, IngestError) and error.code != "ASR_FAILED":
                        raise
                    if self.device == "cpu":
                        raise IngestError(
                            "ASR_FAILED", "Offline inference failed on CPU.", "transcribing"
                        ) from None
                    self.device, self.compute = "cpu", "int8"
        finally:
            self.last = time.monotonic()
