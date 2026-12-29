---
name: flow-takes
description: Generate images, videos, music, editable SVGs and transparent layers programmatically using a Google Flow account and its credits through Flow Agent. Use for Google Flow, Flow Music, Nano Banana in Flow, Flow uploads, balance, history or retakes.
license: Apache-2.0
---

# Flow Takes

Use the bundled Python client to call the local Flow Agent API. The Flow Agent Chrome extension connects the person's signed-in session. Send prompts, references and settings through the API. Never drive the website, request cookies or switch to another account, project or provider.

Set `$SKILL` to the folder containing this file. Use Python 3.10+ and work from the user's workspace. Results are JSON.

## Start with the request

- **Install, connect, or fix readiness.** Follow [setup](references/setup.md). Check an existing Flow Agent before installing another copy. For the offline demo run `python3 "$SKILL/scripts/takes.py" demo --out ./first-take` and stop.
- **Check credits or generate.** Run `python3 "$SKILL/scripts/takes.py" status`. For recent results use `history --limit 5`. Follow [generation](references/local.md) for models, uploads, frames, IDs and examples. If asked to plan only, use `plan` offline.
- **Continue a project.** Run `status PROJECT` before creating another take. Use [project commands](references/project.md) for imports, retakes, verification and recovery.

## Create through Flow Agent

Pick a short shot name. Preserve the exact brief, speakers, references and frame order. Defaults are Nano Banana 3 square images, Omni Flash 10-second landscape video and Flow Music's standard producer. Pass known media IDs to reuse assets.

Confirm the intended project, profile, uploads, settings and spend are covered by the request. The credit balance is not a price. For a known estimate use the total across outputs and the approved maximum. If no quote is available, ask before accepting unknown charges. Never use zero to hide uncertainty. See [credit controls](references/local.md#credit-controls).

Use `create` for an approved job. To let someone review first, use `plan` then `run` on that same take. Both routes submit through Flow Agent. Stop on sign-in challenges, denied access or quota errors. Respect service and organization restrictions.

If a response is lost, check the saved state and use `resume` for an existing job or result. Never submit again to recover a file. Check the files against the request and report their paths, any incomplete outputs and the review board when relevant. Keep prompts, IDs, keys and journals private.
