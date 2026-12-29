# Optional local Flow server

Use this route only for a person who already operates and trusts a compatible server. New users can use [the browser workflow](browser.md) without one. Flow Takes includes a client only. It does not install, start, update or secure the server or its Chrome extension.

The client connects directly to `http://127.0.0.1:8001` by default. Set `FLOW_TAKES_URL` to a different loopback HTTP(S) origin if needed. For bearer authentication, supply `FLOW_TAKES_KEY` through a protected environment variable. Never paste secrets in chat or a command. Keep the server private and authenticated.

```sh
python3 "$SKILL/scripts/takes.py" doctor --local
python3 "$SKILL/scripts/takes.py" history --limit 5
```

Verify the chosen account and project directly on the server. Keep only that client connected. `run` stops before transmitting any files or prompts if `/v1/credits` cannot confirm exactly one client through `client_count` or a `clients` list. This is a point-in-time check. A server can still change its routing. Check current settings and cost through the service. The amount supplied to `run` is a preflight comparison against the approved quote. It cannot enforce a billing limit at Google or correct an inaccurate quote.

## Plan and send

```sh
python3 "$SKILL/scripts/takes.py" plan image --name cover --prompt 'A blue kettle in winter light' --aspect landscape --out ./launch --via local
python3 "$SKILL/scripts/takes.py" show ./launch cover
```

Check the settings and file list. After approval, substitute the total quote and approved maximum, in credits, for `N` and `CAP`. Use zero only for a confirmed zero-credit operation. A local video requires a positive quote.

```sh
python3 "$SKILL/scripts/takes.py" run ./launch cover --credits N --max-credits CAP --wait 120
python3 "$SKILL/scripts/takes.py" status ./launch
```

`run` can upload input files and sends one generation per planned take. Image, video and music requests use an idempotency key. A service might return multiple music arrangements. `--wait` controls follow-up polling, not the initial HTTP response timeout. A returned `started` state means check again.

```sh
python3 "$SKILL/scripts/takes.py" resume ./launch cover --wait 120
```

`resume` polls an existing job or retrieves an existing result by exact ID from local history. It never submits. If a response was lost without a job ID, check server history and the Flow project. If a download URL is external, the client refuses it. Download through the visible interface, verify the asset, then use [save](project.md).

## API compatibility

| Kind | Endpoint | Inputs |
| --- | --- | --- |
| image | /v1/images/generations | Prompt, optional `--ref` or `--ref-id` repeated in order. Defaults to nb3 and square. |
| video | /v1/videos/generations | Prompt with optional `--start` and `--end`, or references. For edits use `--source` or `--edit-id`. Defaults to landscape and 10 seconds. |
| music | /v1/audio/generations | Prompt. The default producer model determines length. Only use model-specific settings the server supports. |
| layers | /v1/images/layers | `--source` image or `--source-id` |
| svg | /v1/images/svg | Prompt and optional source image or references |
| upload | /v1/upload | `--source` image or video |

Use one input form per role. Media IDs precede local reference files when mixed. Local video accepts 3–15 seconds, up to 10 with an end frame. A video model override must be a valid server model ID. The browser may offer different options. The server must implement `/health`, `/v1/credits`, `/v1/history`, video polling by job ID and managed downloads at `/download/<filename>`. Use `plan --help` for all switches. Old servers may lack some routes.
