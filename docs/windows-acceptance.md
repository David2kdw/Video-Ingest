# Windows and ChatGPT test results

**Test date:** 2026-12-28. These observations cover one private account, one Windows x64
workstation, and one network. Platform access and model behavior may differ elsewhere.

| Component | Tested configuration |
|---|---|
| Runtime | Python 3.12.13, MCP 1.30.0 |
| GPU | NVIDIA GeForce RTX 5060 Ti, 8,151 MiB, driver 621.47 |
| Media tools | yt-dlp 2026.12.12, FFmpeg 9.1, Deno 2.9.7, PyAV 18.1.1 |
| Speech recognition | faster-whisper 1.2.1, CTranslate2 4.8.2 |

## What reached the model

| Check | Observation |
|---|---|
| Local MCP transport | stdio and bearer-authenticated loopback HTTP passed initialization, tool discovery, structured errors, text delivery, and byte comparison for three metadata-free PNGs. Content indices 1, 2, and 3 mapped to 1,250, 7,600, and 18,250 ms. Separate checks covered WAV and MP4 resource reads. |
| Secure MCP Tunnel | Verified the Windows 0.0.23 archive and executable with SHA-256. The diagnostic skipped stdio reachability. The running client reported control-plane polling and MCP initialization as `ok`, using protocol 2025-11-25. Live chat tool calls succeeded. |
| ChatGPT web, 6.3 Astra, Light | The connected private plugin delivered a random string and three images. The model reproduced the text and matched the digits, word, color, shape, and timestamp for every image. The answers were withheld until after the response. |
| Native audio | **5 of 6** fixed-duration WAV challenges matched. The actual counts were 4, 4, 4, 5, 2, 2. The model reported 4, 4, 4, 4, 2, 2. It undercounted the fourth challenge by one. |
| Source audio | The model's Chinese response to a six-second WAV clip agreed with the existing transcript. The test could not establish how the client processed the audio internally. |
| Native video | The model reported that it received only an MP4 `ResourceLink` and could not see the video. Direct playback remains unverified. The target client did not undergo a separate generic file test. |
| Link-only request | In a new chat, a timestamped link prompted the model to inspect the corresponding frame and overview without an explicit plugin selection or mention. |
| Skill and privacy | The private v1.1.0 skill matched the repository copy at the time of verification. The app binding and presentation stayed unchanged. Scope remained `USER` and visibility `PRIVATE`. Local imports and platform cookies stayed disabled. Global permissions were unchanged. |

The [local probe](runs/prototype-local-verification.json) and
[deployment check](runs/deployment-verification.json) cover protocol behavior.
The [host comparisons](runs/windows-host.json) cover actual browser responses.
An operator converted the observed answers to typed JSON, translated color and shape
names to English, and used `record_host_probe.py` for strict comparison. The published
record omits the private answer keys, chat history, account addresses, and challenge
answers. The client did not generate the comparison results automatically.

## Bilibili test with a long video

The test used a public Chinese-language video. The platform required sign-in for
captions but made the video and audio available without credentials. The following
measurements distinguish first-time processing from later cache hits.

| Stage | Observed result |
|---|---|
| Metadata | A fresh lookup with author metadata took 2.81 s. A cached MCP `resolve_video` call took 0.005 s. |
| Download | The first attempt failed after about 18.43 s because the destination used a nonstandard port. A platform-provided HTTPS alternative succeeded in about 21.07 s. |
| Chinese transcription | `large-v3-turbo` on CUDA with `float16` and voice activity detection produced 1,020 timed segments in the source language. The successful job took 84.687 s, or 85.344 s including polling. An earlier attempt failed with PyAV 19. Pinning 18.1.1 resolved the API incompatibility. No manually annotated character error rate was measured. |
| GPU memory | Approximately one `nvidia-smi` sample per second. Total device usage was 2,296 MiB before the job, peaked at 4,595 MiB in the samples, and fell to 2,072 MiB after idle release. These readings include other processes and can miss short peaks. With a six-second test timeout, the worker was gone after eight seconds. The manager defaults to 180 seconds. |
| Frame inspection | The requested timestamp and both adjacent frames were returned. The first call took 0.293 s and the cached repeat took 0.008 s with `cache_hit=true`. Cropping and 2× zoom also worked. |
| Search | A transcript query located a spoken phrase. Reviewing the corresponding frame revealed a timing difference between speech and burned-in subtitles. |
| Visual verification | The operator decoded the MCP `ImageContent` locally. The model independently identified matching text and character details without seeing an answer key. |
| Overview | Two pages of 12 samples each, with decoded presentation timestamps. Preparation took about 1.526 s including polling and reuse took 0.023 s. The model identified both the first and last tiles of the first sheet and read their subtitles. |
| Cancellation | A `normal` job covering 70–190 s reached `running` and `sampling` before cancellation. The client observed `cancelled` after about 0.215 s. Committed media remained available. Separate cancellation checks stopped short audio jobs on low-memory CUDA and CPU. |
| Disk use | About 80 MB of media and derived artifacts. Logical directory sizes were approximately 2.42 GB for `.venv`, 0.92 GB for `.tools`, and 1.62 GB for the turbo model. These figures exclude the shared uv cache, test fixtures, SQLite, and probes. |

The [redacted local MCP report](runs/windows-video.json) comes from
[verify_sample.py](../scripts/verify_sample.py). The media and transcript were already
cached before that run. A configuration path change gave the first preparation request
a different job key, but it reused the existing artifacts. The 0.51 s transcript step
did not run inference again. The original frames and contact sheets remain private
under `.tmp/evidence/`.

## Additional checks and limitations

- Both the [long YouTube sample](runs/windows-youtube.json) and the
  [19-second sample](runs/windows-youtube-short.json) required sign-in on the test
  network. The first run classified the error as unavailable. After the extractor gave
  authentication errors priority, the rerun returned `AUTH_REQUIRED`. No cookies or
  access-control workarounds were used. YouTube media acquisition remains unverified
  on this machine.
- The Windows TUN adapter initially returned synthetic addresses in the `198.18` range.
  The server rejected them. A targeted DNS-over-HTTPS lookup with public-address checks
  resolved that issue. An initial Bilibili request also returned HTTP 412. Resolution
  succeeded after using the platform-specific DNS route. System network settings stayed
  unchanged.
- Installation, repeat installation, desktop startup, stop, restart, isolated DPAPI
  reads and writes, and live tunnel calls were tested. TinyGrailMCP files, settings, and
  service state were left untouched. Its tunnel client was not observed running, so
  simultaneous operation of the two tunnels remains unverified.
- CUDA `int8_float16` and CPU `int8` both transcribed the English speech fixture
  correctly. The observed 26.67 s and 7.38 s include cold starts and cannot establish
  steady-state performance. The PyAV failure triggered CPU fallback, which hit the same
  error. The test did not isolate a GPU fault to verify a successful automatic fallback.
- The initial native Windows suite recorded **194 passed, 0 skipped in 86.39 s**,
  including upstream tests and nine additional cases. Tests covered variable frame
  rates, short videos, missing audio, silence, Chinese and English speech, model reuse,
  cuts, cropping, search cursors, private-network rejection, and live probes. Ruff,
  `uv lock --check`, and `uv pip check` passed. No fresh Linux run was performed.
  Windows checks excess writes through Job Object accounting. The Windows test checks
  rejection after writing, while POSIX retains the single-file hard-limit assertion.
- Bare BV IDs and full URLs were tested live. Automated tests cover normalization of
  b23.tv, share messages, and multipart links. End-to-end downloads through short links
  and multipart sources remain untested. Japanese search fixtures do not establish
  Japanese or mixed-language ASR accuracy. The upstream 20-link matrix and public
  multi-tenant deployment remain open.

## Full-transcript reading update, private plugin v1.2.0

This update covered local MCP regression tests, tool discovery, and plugin file
verification. The browser conversations above took place on the earlier version.
No chat messages were sent for the v1.2.0 check.

The test copied the cached transcript into an isolated data directory and used a real
stdio `ClientSession` to page through `read_transcript` until `next_cursor` was null.
All three modes returned the same 1,020 cues in order with matching text and start
times. Compact mode returned 512 cues on the first page and 508 on the second.
Each page carried its transcript body once, in `TextContent`.

| Read mode | Pages | TextContent characters | Serialized MCP result bytes |
|---|---:|---:|---:|
| Structured, default 24 cues | 43 | 322,631 | 697,729 |
| Structured, 200 cues | 6 | 288,271 | 625,272 |
| Compact, `limit` omitted | 2 | 23,744 | 44,281 |

Character counts include page headers. Byte totals measure UTF-8 JSON for each
`CallToolResult`, excluding null fields and transport envelopes. Compact mode reduced
the character count by about 92.6% relative to the structured default. Actual ChatGPT
token usage was not measured.

**198 local tests passed.** The additional checks covered page boundaries, timestamps
past one hour, multiline cues, coverage gaps, unauthorized cache access, missing files,
language selection, and reuse of an existing overview during combined preparation.
The settings page confirmed a tool refresh. The tunnel reported complete discovery of
all 11 tools. The private plugin version and skill were read back successfully.
Conversation behavior on the updated skill remains a separate user check.
