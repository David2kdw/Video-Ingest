# Verify a private deployment in two steps

The original prototype ran on an existing Linux workstation with process locks and resource
limits. You can use a local checkout without buying a domain or a cloud server. The commands
below assume a [provisioned Linux checkout](deployment.md). For the integrated Windows
workflow, see [ChatGPT setup](chatgpt.md).

Record the actual account plan, workspace type, developer-mode availability, tunnel
permissions, and model. Personal use can involve a managed workspace. Developer mode alone
does not establish network reachability or image support.

## Step 1. Check local delivery

From the repository root, run the independent probe checker.

```bash
.venv/bin/python scripts/check_probe.py
```

The checker starts temporary MCP servers and calls `probe_text` and `probe_images` over
stdio and authenticated loopback HTTP. It verifies the random text, decodes three real PNG
blocks, compares their bytes, and checks how each image maps to its source time. The
random answers are absent from the tool's public text and structured metadata.

The [local report](runs/prototype-local-verification.json) documents transport. This test
does not contact a video platform or show what the ChatGPT model can see. That separation
lets you diagnose delivery failures independently of download failures.

## Step 2. Check the target ChatGPT account

Confirm the workspace, available connection types, authentication requirements, and model
before selecting a route. Use one of the following transports for the standalone probe.

- **stdio** — From the repository root, run `.venv/bin/python -m server.probe`. If the
  client cannot set a working directory, give it the absolute paths to `.venv/bin/python`
  and `scripts/run_probe.py`. The launcher accepts `--transport`, `--port`, and `--data-dir`.
- **Loopback HTTP** — Configure a private `VIDEO_INGEST_TOKEN` of at least 32 characters
  in the server environment and use the same bearer token in the authorized client or
  gateway. Then run the command below.

```bash
.venv/bin/python -m server.probe --transport streamable-http --port 8766
```

The HTTP endpoint is `http://127.0.0.1:8766/mcp`. A local client can reach it directly.
A remote host needs an approved private connection.

### Connect the standalone probe through a tunnel

The [Secure MCP Tunnel documentation](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)
reviewed on 2026-09-22 described forwarding to local stdio over an outbound connection.
Check the target workspace association and permissions. Keep the runtime key out of chat
and the repository.

For the manual Linux path, install the tunnel client and create a tunnel first. Run the
following command from the repository root, adding `--client /absolute/path/to/tunnel-client`
if the binary is outside `PATH`.

```bash
.venv/bin/python scripts/configure_tunnel.py --tunnel-id tunnel_YOUR_ID --target probe
```

The script writes a local profile under the ignored `.runtime/tunnel/probe/` directory.
It neither stores the key nor starts the connection. Set `CONTROL_PLANE_API_KEY` privately
and run the printed `doctor` and `run` commands. Select the same tunnel when adding the
custom MCP server in ChatGPT.

If the account lacks a tunnel option, record the available connection types and consider
a private HTTPS gateway that supports the required authentication. For this standalone
test, connect the probe first and switch to the video backend after verification.
The [Windows results](windows-acceptance.md) cover the integrated path separately.

### Ask for independent answers

In the connected ChatGPT web session, send one challenge at a time.

> Call `probe_text` once. Keep the returned `probe_id` and repeat the exact random
> string in a JSON object with the key `text`. Report any tool error.

> Call `probe_images` once. Keep the `probe_id`. Read each image directly and return the
> arrays `digits`, `words`, `colors`, `shapes`, and `timestamps_ms` in image order.
> Use strings for the six-digit numbers, lowercase English for colors and shapes,
> and integers for milliseconds. If you cannot read an image, say so without guessing.

Do not share `private_ground_truth.json` or upload the locally generated images into the
conversation. Each run needs a fresh challenge and separate evidence of the call and reply.
Compare every answer with the corresponding timestamp.

### Record and compare the answers

Save redacted conversation text or screenshots and a separate answer JSON file in
`.runtime/host-validation/`. Omit credentials, account identifiers, and personal information.
Keep only the requested answer fields in the JSON. Pass `probe_id` separately.
Use the [exact answer formats](compatibility_matrix.md) and record each probe within
**30 minutes** of generation.

```bash
mkdir -p .runtime/host-validation
# Save the evidence and answer first. Replace each placeholder with the observed value.
.venv/bin/python scripts/record_host_probe.py \
  --probe-id probe_REPLACE_WITH_ACTUAL_ID \
  --connection secure-mcp-tunnel \
  --host 'ChatGPT web' --host-version 'client version or test date' \
  --model 'model used' --account-mode 'plan and workspace type without identifiers' \
  --evidence .runtime/host-validation/captured-response.txt \
  --answer-json .runtime/host-validation/answer.json
```

Specify the actual connection. The options are `secure-mcp-tunnel`, `private-https-gateway`,
`local-stdio`, and `local-http`. The two local transports cannot establish web-host
compatibility. If you customized `--data-dir`, pass the same directory to the recorder.
For the Windows manager's integrated probes, use `--data-dir .runtime/live/probes`.

The recorder compares the submitted values with the private answer key and writes the
answer, client information, and evidence checksum to `docs/runs/host/<probe_id>.json`.
This fork ignores both the raw evidence and the per-probe reports in Git. Keep the
original evidence private because the recorder cannot independently authenticate its
origin. Use `--unsupported --reason 'observed limitation'` only for an observed limitation.
Leave untested cases pending.

## Interpret failures

| Layer | Evidence and next step |
|---|---|
| Account | Confirm developer mode, workspace access, and tunnel permissions. A disconnected account leaves perception untested. |
| Network | Verify local delivery, then remote reachability. An inaccessible endpoint tells you nothing about image support. |
| Runtime | Record the exact dependency or process failure from step 1 before changing infrastructure. |
| Media delivery | Compare local PNG decoding with the actual web model's response. Classify each modality independently. |

## Keep separate records for each stage

| Stage | Evidence required | What remains open |
|---|---|---|
| Acquisition | The backend obtains bytes, probes the file, and records the platform and result. | Caption availability and client perception |
| Processing | The backend returns real caption or ASR segments and frames with source times. | Delivery to ChatGPT |
| Web host | A real session reads random text and pixel-only answers at the correct times. | Native audio and video support |
| End-to-end viewing | The model answers questions about an authorized video using returned text and frames, citing the right times. | Other platforms, samples, and client configurations |

The original minimum target was text and images. Audio, video, and the full platform matrix
have independent acceptance criteria. See the [upstream acceptance report](acceptance_report.md)
and [compatibility matrix](compatibility_matrix.md).
