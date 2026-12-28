# Connect Video-Ingest to ChatGPT

This guide covers the private Windows deployment. The desktop manager runs the tunnel
client, which starts the MCP server over stdio. The connection goes out from your computer.
You do not need a public server URL or an inbound firewall rule.

For local clients, see [Linux and standalone deployment](deployment.md). For a test without
any video downloads, see [the independent probe](personal_prototype.md).

## 1. Configure a dedicated tunnel

1. Create or select a tunnel in [OpenAI Platform](https://platform.openai.com/settings/organization/tunnels).
   Check that it belongs to the ChatGPT account or workspace you want to use.
2. Give a dedicated restricted runtime key **Tunnels Read + Use**. Creating and managing
   tunnels requires **Manage**. Keep the runtime key, tunnel ID, and profile separate from
   those of other services. See the [Secure MCP Tunnel guide](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels).
3. Run `Install.cmd`, then `Set-Key.cmd`. Enter the tunnel ID and paste the key at the
   hidden prompt. Alternatively, open `Start.cmd` and use the third tab in the Chinese
   desktop manager to save both values. Windows DPAPI encrypts the key for the current
   Windows user. Never paste it into chat, a command argument, or the plugin description.
   Keep it out of screenshots.
4. Start the manager and leave it running. The first long poll can take several dozen
   seconds. Wait for the control plane to report `ok`.

## 2. Add the private connection

Open the [ChatGPT plugin directory](https://chatgpt.com/plugins) and choose
**Add → Add custom MCP server**. The labels may vary with your client language.

| Field | Value |
|---|---|
| Name | `Video-Ingest` |
| Connection | **Tunnel** |
| Tunnel ID | The dedicated ID from step 1 |
| Authentication | **No authentication** for the stdio backend inside the tunnel |

The tunnel client still authenticates to the control plane. The backend needs no second
OAuth flow for this private stdio configuration. Keep direct HTTP endpoints private and
authenticated.

Review the trust notice, create the plugin for your own account, and connect it. Keep
the default permission prompts for actions that change state. If the option is missing,
check developer mode, custom MCP permissions, and workspace access.

Verify that discovery lists [11 tools](../README.md#mcp-tools). Adding a connection alone
does not install files from this checkout. Attach the [viewing skill](../plugin/skills/video-ingest/SKILL.md)
to your private plugin or use it as project instructions. The tested private deployment
included this skill.

## Check what the model can perceive

Start a new conversation with Video-Ingest selected. Record the client, model, and mode.
Use a fresh challenge for each attempt. Send the following prompts separately and wait for
an answer before checking the result.

**Text**

> Call Video-Ingest's `probe_media` once with `kind="text"`. Repeat the random string
> exactly and include the probe ID.

**Images**

> Call `probe_media` once with `kind="images"`. In order, give the source time in
> milliseconds, six digits, word, color, and shape for each of the three images. Include
> the probe ID. If you cannot see the pixels, say so without guessing.

**Audio, video, and files**

> Call `probe_media` separately with `kind="audio"`, `"video"`, and `"file"`. Count the
> beeps you can hear, read the three numbers you can see in the video in order, and
> repeat the random text you can read from the file. Keep each probe ID. Report any
> unavailable input and do not infer answers from file sizes.

Use the rightmost button in the manager's action row to compare each answer with the
matching `probe_id`. Challenges expire after 30 minutes. Keep the answer key on the host.
The image answers exist only in the PNG pixels and the private local record.

The audio challenge uses a fixed-duration WAV `AudioContent` block with two to five beeps.
Repeat it because a single guess may be correct. Video and file probes use `ResourceLink`
and depend on client resource support. A successful tool call, a download button, or a
ready tunnel alone cannot establish what the model perceived.

For an end-to-end check, choose a video you have permission to process. Ask about a
specific frame, search for a spoken phrase, and compare when the words appear and when
they are spoken. Try a full overview and a follow-up question. If the client exposes only
image metadata, record the limitation and client version. See the [test results](windows-acceptance.md)
for an example of separate transport and perception checks.

## Using the viewing skill

The v1.2.0 workflow reads the available transcript in order and browses contact sheets
across the full timeline before revisiting details. A timestamp in a link highlights a
moment of interest. To limit the scope, ask to watch only a particular interval.
The skill keeps long videos manageable by tracking adjacent ranges and distinguishing
what the model heard, saw, and read.

Skill updates do not require reinstallation. When the backend tool schema changes,
open the private plugin's settings and choose **Refresh tools**. This includes the
`format` parameter added to `read_transcript`. Try a new conversation if an existing one
still uses older definitions.

## Troubleshooting

| Symptom | What to check |
|---|---|
| `doctor` skips `mcp_server_reachable` | This is possible with stdio. Check the actual connection and tool discovery separately. |
| Control plane is `ok` but MCP says `not_observed` | Polling works. The client has yet to observe an MCP request. Refresh tools or run a probe. |
| Control-plane failures persist | Check the account association, key permissions, network, and system clock. The manager displays selected diagnostic checks only. |
| Tool list looks stale | Refresh tools, then restart the manager if needed. |
| A frame or segment is unavailable | Prepare `video` or the matching `visual_index` and check the job status. |
| An image response exceeds the limit | Reduce `radius`, narrow the interval, or request one frame at a time. Test resource handling separately. |

The main server includes `probe_media`. If you run the standalone probe over HTTP,
set a separate `VIDEO_INGEST_TOKEN` of at least 32 characters.
