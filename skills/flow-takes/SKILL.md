---
name: flow-takes
description: Use Google Flow or Flow Music to create images, videos, songs, editable SVGs or PNG layers, upload references, and save verified takes to a local project. Use when the person requests Google Flow, Flow Music, Flow Takes or a retake in an existing Flow Takes project.
license: Apache-2.0
---

# Flow Takes

A shot is one named deliverable. Each new version is a take. Keep the versions the person already has.

Use Python 3.10+ and the folder containing this file. Substitute that absolute folder for `$SKILL` in examples. Run from the user's workspace. Use `python` on Windows if needed.

- **Install or try it.** Follow [setup](references/setup.md). The bundled demo works offline. Installation never needs a paid test.
- **Create in Google Flow.** Follow [browser](references/browser.md). Use Browser Sense and the person's chosen account. The agent operates the visible controls. The Python tool records the work and checks the downloads.
- **Existing local API.** Only when the person has chosen a compatible running server, follow [local](references/local.md). Never change routes after an ambiguous submission.
- **Existing project.** Run `status` first. Use [project commands](references/project.md) to recover an export, import files, compare versions or make a retake.

```sh
python3 "$SKILL/scripts/takes.py" status ./launch
python3 "$SKILL/scripts/takes.py" show ./launch 02-flight
python3 "$SKILL/scripts/takes.py" board ./launch
```

## Before submitting

Preserve exact dialogue, reference order and the requested frames. Name each deliverable once. For a series, keep a short list of names, inputs, settings and quoted totals. Reuse approved assets. When the person asks for a revision, plan only that shot with `--retake`. If they want a plan only, stop after planning.

Use only where the service and the person's organization allow automation. When access is restricted or the cost can't be established, offer to [import](references/project.md) a file the person downloads themselves.

Confirm the intended account, project, uploads, count and current cost. Obtain approval for any spend or file transfer outside what the person already authorized. Count an uncertain submission against the remaining approved budget until reconciled. Never invent a price from a model name or the account balance. Stop on a challenge, refusal or quota limit.

## Before reporting success

A generated asset and a delivered file are different states. After a timeout or missed download, recover the existing result. Never repeat a submission just to get the file. Verify the saved paths and inspect the media against the brief. Mention any missing parts. Link the requested files and the local board. Keep prompts, project records and account details private.
