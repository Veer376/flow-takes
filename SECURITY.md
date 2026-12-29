# Security and privacy

Report a vulnerability [privately on GitHub](https://github.com/Veer376/flow-takes/security/advisories/new). Include the version, platform and minimum steps needed to reproduce it using dummy data. Keep secrets, cookies, browser snapshots, account identifiers, signed URLs, private files and real project journals out of reports. Fixes target the latest published preview.

## What has access

- **Local demo and imports.** The Python helper uses the standard library. The offline demo, import, planning, review and file checks make no network requests. The example website requests its own static assets. It has no upload handler or analytics script.
- **Browser.** [Browser Sense](https://github.com/Veer376/browser-sense/blob/main/SECURITY.md) is a separate installation. It uses Microsoft's Playwright CLI. A paired browser extension can expose cookies and signed-in sessions across the entire connected profile. Prefer a dedicated profile. Sign in on the service yourself. Never paste pairing tokens, passwords or sign-in codes into chat.
- **Service and agent.** Google receives prompts and files submitted to Flow. Your agent provider may receive whatever the agent sees, including snapshots, paths and command output. Use authorized files and accounts only. Follow [Google's terms](https://policies.google.com/terms) and your organization's rules. If automation is restricted, import downloads manually.
- **Optional local client.** Only use a service you operate and trust. It can submit jobs and receive files. `FLOW_TAKES_URL` accepts loopback origins only. The client uses direct connections, refuses redirects and will not follow off-origin download URLs. It only sends `FLOW_TAKES_KEY` to the configured service. Protect the environment, limit access to the service and confirm the intended account.
- **Installation and updates.** The skills installer has its own [telemetry policy](https://skills.sh/docs/faq). Use `--no-telemetry` when installing to opt out. Only an explicit `check-update` requests release metadata from GitHub. It never installs or executes a release.

## What stays on disk

Choose a private, trusted working folder. The journal at `.flow-takes/takes.sqlite3` contains prompts, source paths, file hashes, service IDs, visible labels, timestamps and quoted costs. New journals include a Git ignore rule. That rule cannot remove files already tracked or keep them out of cloud backups. Command histories and browser downloads may also contain private material.

Do not run requests from someone else's journal. Treat paths, labels, website text and downloaded content as untrusted data. The HTML review includes shot names, upload labels and relative links to media. Share only the outputs you intend to disclose. Inspect SVGs before opening them in a full editor. Structural checks are limited and cannot guarantee safety or complete playback.

## Spending and recovery

A saved start receipt is a record of intent. It cannot prove that the service processed or billed a job. Check the original project or job history after timeouts. Never retry a generation just to recover a file. The configured credit limit applies to the quote supplied by the operator for one take. It cannot enforce prices, quotas or a service-wide budget.

Removing the skill leaves projects, downloads and the separate browser installation intact. To disconnect the browser, follow the [Browser Sense removal guide](https://github.com/Veer376/browser-sense/blob/main/skills/browser-sense/references/setup.md#remove-it).
