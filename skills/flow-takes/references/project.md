# Project commands

Use one writable, trusted project folder. These examples assume the skill path is in `$SKILL`. All normal results are JSON. Errors have nonzero exit status. `--help` explains each command.

```sh
python3 "$SKILL/scripts/takes.py" demo --out ./first-take
python3 "$SKILL/scripts/takes.py" status ./first-take
python3 "$SKILL/scripts/takes.py" show ./first-take 02-flight
python3 "$SKILL/scripts/takes.py" verify ./first-take
python3 "$SKILL/scripts/takes.py" board ./first-take
```

`status PROJECT` lists the take numbers, states and paths. With no project, `status` checks Flow Agent and the credit balance. `show` includes the current prompt, local inputs and options. Keep that output private. `verify` rechecks file structures and SHA-256 hashes against the journal. A structural check cannot tell if dialogue, faces or motion match the brief. Inspect the result too.

## Keep a version

```sh
python3 "$SKILL/scripts/takes.py" import image --out ./launch --name cover ./art.jpg
python3 "$SKILL/scripts/takes.py" import image --out ./launch --name cover --retake ./night.jpg
python3 "$SKILL/scripts/takes.py" board ./launch
```

The board is `launch/takes.html`. Open it locally. Each shot keeps its own folder, such as `cover/take-02/cover.jpg`. Previous takes stay intact. To request a fresh generation, use `plan` with the same name, the complete revised request and `--retake`. To continue from an earlier export, pass the exact file the user picked. Omitted options and inputs are not inherited.

## Recover work

| State | Action |
| --- | --- |
| planned | Check the full request. Nothing was submitted by the tool. |
| started | It may have been charged. Look for the result in the correct Flow project. Use `resume` for a job with an ID. |
| ready | The local server returned a result. Try `resume` to recover by download path or ID or `save` with the completed download. |
| saved | Use the files or upload label. Run `verify` for a new integrity check. |
| failed / abandoned | Establish whether a charge occurred. Start another take only if the person wants another attempt. |

```sh
python3 "$SKILL/scripts/takes.py" save ./launch cover ./download.png
python3 "$SKILL/scripts/takes.py" save ./launch cutouts ./background.png ./kettle.png
python3 "$SKILL/scripts/takes.py" finish-upload ./launch still --label 'Blue kettle'
```

For a missed submission, cancelled plan or lost result, `abandon PROJECT NAME` closes the attempt locally. It cannot cancel a remote job or return credits. Never use it to silently retry. If an error leaves a folder of exports, inspect and preserve it first.

## Files

Images can be PNG, JPEG or WebP. Layers must be distinct PNGs of the same size. Video accepts MP4 or WebM. Music accepts individual M4A, MP3, Ogg or WAV files. Download the individual tracks before saving. For SVG, use self-contained exports without scripts, external URLs or remote fonts. `hybrid: true` means raster content is embedded. File extensions come from the bytes.

The private `.flow-takes/` folder contains the SQLite journal, including prompts, absolute input paths, file hashes, media IDs and quoted costs. Keep it with the project, away from version control. Do not run a job from another person's journal. For sharing, send only the selected output files. The board uses relative links and needs the adjacent shot folders to display.
