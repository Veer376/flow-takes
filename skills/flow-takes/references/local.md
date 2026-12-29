# Generate through Flow Agent

The client talks directly to a trusted loopback API, normally `http://127.0.0.1:8001`. The Flow Agent extension provides the signed-in connection. The service uses the selected account's credits and entitlements. Follow [setup](setup.md) if it is unavailable.

```sh
python3 "$SKILL/scripts/takes.py" status
python3 "$SKILL/scripts/takes.py" history --type video --limit 5
```

`status` checks the backend, extension, session and available credits. `status ./film` reads a local project without contacting Flow. History types are `image`, `video`, `music`, `audio`, `svg` or `all`.

## Credit controls

Check the current estimate for the chosen operation and output count. `/v1/credits` reports a balance. Models, subscription access and prices can change. Do not infer cost from the balance, duration, examples or an old table.

- For a known total, substitute the estimated total for `N` and the approved maximum for `CAP`. Supply both as nonnegative integers. The client compares them and checks the balance before starting. It cannot enforce billing at Google. Use zero only for a verified zero-credit operation. Video requires a positive estimate.
- If pricing is unknown, proceed only when the person explicitly accepts an unquoted charge for this specific request and count. Replace both flags with `--allow-unquoted`. Never use it when a price or spending limit was specified. If consent is missing, plan and stop.
- Confirm any file transfers not already authorized. Count an uncertain submission against the remaining approved budget until it is reconciled.

## Send a request

Use `create` for a new approved take. This sends one request through Flow Agent and saves results locally. A reference or start frame can require an upload first. The examples are alternatives. Only run the requested operations.

```sh
python3 "$SKILL/scripts/takes.py" create image --out ./film --name fox \
  --prompt "An orange paper fox sitting beneath a crescent moon" --model nb3 --aspect square \
  --credits N --max-credits CAP
```

For a plan that the user can inspect, omit all spending flags and start with `plan`. Review the prompt and inputs before calling `run` on the same take.

```sh
python3 "$SKILL/scripts/takes.py" plan video --out ./film --name leap \
  --prompt "The fox takes a running leap. Keep the camera still." --start ./fox.png --duration 10
python3 "$SKILL/scripts/takes.py" show ./film leap
python3 "$SKILL/scripts/takes.py" run ./film leap --credits N --max-credits CAP --wait 300
```

## Inputs and models

| Operation | Arguments and defaults |
| --- | --- |
| `image` | `--prompt`. Nano Banana 3 (`nb3`), square. Other model IDs depend on the backend. Use `--ref` or `--ref-id` for references, `--seed` for reproducibility, `--aspect landscape`, `portrait`, `square`, `4x3` or `3x4`. |
| `video` | `--prompt`. Omni Flash, 10 seconds, landscape. Choose portrait or landscape. Use `--start` and optionally `--end`, or references. IDs use `--start-id` / `--end-id`. The client accepts 3–15 seconds, up to 10 with an end frame. Selected models may impose narrower limits. |
| Video edit | `video --source ./clip.mp4` or `--edit-id ID` and a prompt. No start or end frame, seed, model override or batch. |
| `music` | `--prompt`. Flow Music, Lyria via `producer:standard`. Describe vocals, lyrics or instrumentation in the prompt. Producer chooses length and may return multiple arrangements. No seed, loop or fixed duration on the producer model. |
| `layers` | `--source ./forest.png` or `--source-id ID`. Saves distinct PNGs on a common canvas. |
| `svg` | `--prompt` and optional `--source`, `--source-id` or references. Requires eligible Flow Tools access. Some layers are embedded raster images. Google Fonts imports are removed for local review, so lettering can use an installed fallback. |
| `upload` | `--source ./file.png` or a supported video. Returns a media ID for reuse. |

Use one form per input. Repeat `--ref` for more files or `--ref-id` for existing assets. If mixed, IDs come first. For a specific interleaved order, upload the necessary local files first and use IDs in the required order. Use `--count` for 1–20 images or videos or up to 4 music variations. The service may deliver a different count. Review every returned file and report any shortfall.

## Other examples

```sh
python3 "$SKILL/scripts/takes.py" create upload --out ./film --name source --source ./forest.png --credits N --max-credits CAP
python3 "$SKILL/scripts/takes.py" create layers --out ./film --name scenery --source-id MEDIA_ID --credits N --max-credits CAP
python3 "$SKILL/scripts/takes.py" create svg --out ./film --name poster --source ./fox.png --prompt "Keep the fox and add editable NIGHT FOX lettering." --credits N --max-credits CAP
python3 "$SKILL/scripts/takes.py" create music --out ./film --name score --prompt "Instrumental, soft plucked strings rising into a single bright chime." --credits N --max-credits CAP
python3 "$SKILL/scripts/takes.py" board ./film
```

## Recover without spending again

A `started` or `ready` result means work may already have been charged. Read `show PROJECT NAME` first. Use `resume PROJECT NAME --wait 300` to poll an existing job or retrieve a managed download. It never submits. The wait limit applies to polling after the initial response. Image, video and music requests also carry per-take idempotency keys.

If no job ID or download remains, check `history` and the selected Flow project for the existing asset. Never automatically retry a submission or change providers after a timeout. Use [project recovery](project.md#recover-work) to save a recovered file. To change just one shot, keep the same name and supply `--retake` with the full revised parameters.
