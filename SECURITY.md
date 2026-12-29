# Security and privacy

Report a vulnerability [privately on GitHub](https://github.com/Veer376/flow-takes/security/advisories/new). Include a small reproduction with dummy data, platform and version. Keep cookies, passwords, keys, signed URLs, account identifiers, private media and project journals out of reports.

## Upgrading from the first preview

The [December 29 registry report](https://skills.sh/veer376/flow-takes/flow-takes/security/snyk) at 17:07 UTC assessed the 0.1.0 setup. It flagged the separate browser tool, clipboard pairing and access to page content. That setup was removed in [the API release](https://github.com/Veer376/flow-takes/commit/2a8443bdae037d574e9bf3f680d0ecafd0496cf8). Review the installed version with `takes.py doctor` and compare its permissions with the current code. Registry pages can lag behind GitHub.

If you paired a general-purpose browser tool solely for 0.1.0, revoke that pairing and disable its extension. Flow Takes never needs a clipboard token. Version 0.2.0 uses its own paired connector and a foreground service. It still requires access to your signed-in Flow tabs. Review those permissions and the pinned source before enabling it.

## What connects to what

- **Local work.** The demo, file checks, import, planning and board creation use Python's standard library. They do not contact Google. The public example website serves static files and has no upload handler or analytics script.
- **Setup.** The skills installer has a separate [telemetry policy](https://skills.sh/docs/faq). The explicit `setup` command uses Git and uv to install the pinned [Flow Agent runtime](https://github.com/Veer376/flow-agent/tree/flow-takes) and locked dependencies. Review that code and the [extension permissions](https://github.com/Veer376/flow-agent/blob/flow-takes/flow-extension/manifest.json) before enabling it. The skill ZIP contains a client and installer. The runtime is distributed separately.
- **Agent.** Your agent runs the Python client with access to your project and the local service. Your agent provider may receive prompts, paths, outputs or files it sees. Use a trusted workspace and only submit files and prompts you are authorized to share.
- **Local API.** The managed service listens on loopback (`127.0.0.1:8001` by default) and requires a key for generation, history, credits and downloads. The managed client checks the server's identity on each connection before sending the key. The connector and server verify one another on a separate WebSocket before exchanging work. Other software running as you may have access to local files and services. Keep the port private. The client accepts only loopback origins and managed download paths. If you configure an external installation through `FLOW_TAKES_URL`, verify the server first and supply its credential using `FLOW_TAKES_KEY` privately.
- **Chrome.** The connector can run code in Flow and Flow Music tabs, open those sites and submit requests using your signed-in sessions. It can see prompts, media and service responses. The extension uses local storage for connection preferences and session storage for pending responses. Keep one intended profile connected. Prefer a separate profile. Never paste credentials into chat.
- **Google.** Flow and Flow Music receive submitted prompts, inputs and requests. Use the integration only where authorized and follow [Google's terms](https://policies.google.com/terms) and your organization's rules.

## What stays on disk

The default managed runtime directory is `~/.local/share/flow-takes`. The service uses a private local `server.key` and a separate `runtime/flow-extension/pairing.json` for Chrome. Never share the installed extension folder. The service keeps downloads and history under `output/`. Keep those files and local logs private. Manual installations may use different locations.

Each project has its own private `.flow-takes/takes.sqlite3` journal containing prompts, local paths, hashes, media IDs, job IDs, managed download paths, timestamps and approvals. The Git ignore rule does not protect tracked files, backups or synced folders. Command history can also contain private data. Only run requests from journals you trust.

Review boards link to files with relative paths. Share only the outputs you intend to disclose. Check generated media before opening it in editors or publishing it. The SVG validator rejects active content and external resources. Local validation checks structure and integrity, and cannot guarantee safety, playback or creative quality.

## Spending and recovery

A successful submission can use credits even if the download fails. Check project status, job ID and history first. Never submit a second generation simply to recover an output. An estimate and an approved maximum are local checks against the supplied numbers. Google controls the final charge. The explicit `--allow-unquoted` option accepts an unknown cost for one request. Do not use it for an account with a specific budget or without authorization.

To disconnect, stop the server and disable or remove the extension. Removing the skill leaves the runtime and project files on disk. Preserve any media you need before removing those directories.
