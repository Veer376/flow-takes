<p align="center"><a href="https://veer376.github.io/flow-takes/"><picture><source media="(prefers-reduced-motion: reduce)" srcset=".github/readme/poster.webp"><img src=".github/readme/takes.webp" width="100%" alt="Flow Takes. Run Flow from code. A red mail plane flies over a bay by day, then by moonlight. Only the middle shot changes."></picture></a></p>

<p align="center"><b>Give Codex or Claude Code programmatic access to your Google Flow credits.</b><br>Images, video, music, editable SVGs and transparent PNG layers through the local Flow Agent API.</p>
<p align="center"><a href="https://veer376.github.io/flow-takes/">Demo</a> &nbsp;·&nbsp; <a href="#installation">Install</a> &nbsp;·&nbsp; <a href="https://veer376.github.io/flow-takes/media/flow-takes.mp4">15s walkthrough</a> &nbsp;·&nbsp; <a href="https://veer376.github.io/flow-takes/fox/">Fox film</a> &nbsp;·&nbsp; <a href="https://github.com/Veer376/flow-takes/releases/latest">Latest release</a></p>

> “Use Nano Banana 3 to make a paper fox. Split the forest into layers and save a version with the moon higher in the sky.”

Your agent runs Python commands against [Flow Agent](https://github.com/Veer376/flow-agent/tree/flow-takes) on your computer. The Flow Agent extension connects your signed-in Chrome profile. The agent can check your balance, submit a job, reuse media IDs, poll for the result and save each take in your project. Your Google plan determines access and charges.

## Installation

[**Codex setup**](https://veer376.github.io/flow-takes/start/#codex) · [**Claude Code setup**](https://veer376.github.io/flow-takes/start/#claude-code) · [**See the offline result**](https://veer376.github.io/flow-takes/example/takes.html)

Choose one installer. The skill needs Python 3.10+. Review the [source](skills/flow-takes/) and [permissions](SECURITY.md) first. The December 29 Snyk report at 17:07 UTC flagged the v0.1.0 setup. Check the version and review the current connector before connecting your account.

**Codex** — paste this into Codex. If Python cannot find a trusted certificate store, ask the [skill installer](https://github.com/openai/skills#installing-a-skill) to use its Git method. Leave TLS verification enabled.

```text
$skill-installer install https://github.com/Veer376/flow-takes/tree/main/skills/flow-takes
```

**Claude Code** — run this in Claude Code [2.1.275 or later](https://code.claude.com/docs/en/plugins/install#add-a-marketplace-and-install-in-one-command). This adds our GitHub marketplace. Run `/reload-plugins` or start a new session.

```text
/plugin install flow-takes --marketplace Veer376/flow-takes
```

**Try it offline** — on your next turn, ask either agent to do this.

```text
Use Flow Takes to run doctor offline and tell me the version. Run the demo in a new folder and open the local review board. Stop there. Don’t set up a server, sign in, upload anything or spend credits.
```

You should see four verified files across three shots. Expand **Compare with take 01** to see the flight change from day to night. [Tell us where setup got confusing](https://github.com/Veer376/flow-takes/issues/1).

**Connect Google Flow** — have the agent follow the [connection guide](skills/flow-takes/references/setup.md). For a fresh runtime, have Git, [uv](https://docs.astral.sh/uv/getting-started/installation/) and Chrome available. Your agent runs `setup` to install the pinned server and matching extension. Load the printed folder in Chrome, sign in yourself, and choose the project. Keep your keys and cookies private.

**Already running Flow Agent?** Have your agent check `takes.py status` first. Reuse your compatible server and extension. Older builds may lack SVG, layers or Flow Music.

<details>
<summary>Install from a terminal, as a Claude Code plugin or from a ZIP</summary>

For the skills CLI, use Node.js 20+ and select your agent. Review any warnings before confirming.

```sh
npx skills add Veer376/flow-takes -g -a codex --skill flow-takes
npx skills add Veer376/flow-takes -g -a claude-code --skill flow-takes
```

On older Claude Code versions, use these two commands in a session.

```text
/plugin marketplace add Veer376/flow-takes
/plugin install flow-takes@flow-takes
```

For a manual install, download the **flow-takes-v…zip** asset and **SHA256SUMS** from the [release](https://github.com/Veer376/flow-takes/releases/latest). Compare its SHA-256 with the matching line in the manifest. Extract the enclosed `flow-takes` folder into `~/.agents/skills/` for Codex or `~/.claude/skills/` for Claude Code.

For a fresh runtime, use the path reported by the installer. These commands use the usual global skill path.

```sh
SKILL="$HOME/.agents/skills/flow-takes"
python3 "$SKILL/scripts/takes.py" doctor
python3 "$SKILL/scripts/takes.py" setup
```

Open `chrome://extensions`, turn on Developer mode and load the unpacked folder printed by setup. Keep only the intended profile connected. Sign in to [Google Flow](https://flow.google.com/), open your project, and substitute its UUID from the URL below. For music, also sign in to [Flow Music](https://www.flowmusic.app/).

```sh
python3 "$SKILL/scripts/takes.py" serve --project-id PROJECT_UUID
```

Keep the server running. In a second terminal, set `SKILL` as above and run `python3 "$SKILL/scripts/takes.py" status`. The result includes the connection state and available credits. On Windows use PowerShell with `$SKILL = "$HOME/.agents/skills/flow-takes"` and `python` if needed.

</details>

## Generate from code

Ask the agent to handle the commands, or run them yourself. This example prepares a shot locally. Only `run` submits it. Replace `N` with the current estimate for the entire request and `CAP` with your approved limit.

```sh
python3 "$SKILL/scripts/takes.py" plan image --out ./film --name fox --model nb3 \
  --prompt "A paper fox beneath a crescent moon, warm evening light"
python3 "$SKILL/scripts/takes.py" run ./film fox --credits N --max-credits CAP
python3 "$SKILL/scripts/takes.py" board ./film
```

For a single approved command, use `create` with the same inputs and credit flags. A balance check cannot determine the price of a job. See [credit controls and all six operations](skills/flow-takes/references/local.md).

| Ask for | What your agent can do |
| --- | --- |
| A consistent character | Send text and ordered references to Nano Banana 3. Save variants or request a retake with the same seed. |
| A ten-second clip | Use Omni Flash with a start frame, start and end frames, reference images or a video to edit. |
| A layered scene | Request aligned PNGs from Image Extract. Check dimensions and duplicate layers. |
| A poster | Generate an editable SVG. Identify embedded images and preserve live lettering. |
| A soundtrack | Submit to Flow Music and save the returned arrangements separately. |
| A reusable upload | Upload an image or video once and pass its media ID to subsequent requests. |

## The Fox Who Stole the Moon

<p align="center"><a href="https://veer376.github.io/flow-takes/fox/"><img src="website/media/fox/leap.webp" width="740" alt="Watch The Fox Who Stole the Moon. A paper fox leaps for a crescent moon above a forest at dusk."></a></p>

[**Watch the film · 10 seconds**](https://veer376.github.io/flow-takes/fox/) &nbsp;·&nbsp; [See the character sheet](https://veer376.github.io/flow-takes/#fox-images) &nbsp;·&nbsp; [Peel back the forest](https://veer376.github.io/flow-takes/#fox-layers) &nbsp;·&nbsp; [Edit the SVG](https://veer376.github.io/flow-takes/#fox-svg) &nbsp;·&nbsp; [Hear the score](https://veer376.github.io/flow-takes/#fox-music)

Aryaveer made this short before the public release. Nano Banana 3 supplied the artwork, Flow Image Extract separated the forest into five layers, and Flow Music (Lyria) scored the scene. The fox and the paper stage were animated in code.

## Try it without credits

> “Make just the flight a night scene. Keep the harbor and the island as they are.”

[Open Island mail](https://veer376.github.io/flow-takes/) and press **Retake 02 at night**. Then open the [review board](https://veer376.github.io/flow-takes/example/takes.html) and expand **Compare with take 01**. The two files live side by side. Your agent can do the same with your own exports.

The [downloadable example](https://veer376.github.io/flow-takes/media/island-mail.zip) uses four original illustrations bundled with the skill. It works offline without a Google account or credits.

To create the same board on your computer, run `python3 "$SKILL/scripts/takes.py" demo --out ./first-take`. You can also [import existing files](skills/flow-takes/references/project.md) and compare takes locally.

## Verification

The [checks](https://github.com/Veer376/flow-takes/actions/workflows/checks.yml) cover credit checks, all six API operations, job recovery, file validation, packaging, the offline board and the interactive film. We exercised the actual Flow Agent server with simulated Google responses. **Live paid generation is unverified for this release.** The film shows an earlier workflow. Google controls account eligibility and [credit charges](https://support.google.com/flow/answer/16526234?hl=en).

Use this independent integration only where permitted. Google receives the prompts and media you submit. Your agent provider can receive the content the agent sees. Keep project records, local keys and account details private. [Permissions and reporting](SECURITY.md)

## Stay up to date

- **Codex skill installer or ZIP** — run `python3 "$SKILL/scripts/takes.py" check-update` using the actual skill path. Review the release. Back up any edits and move the old folder outside the skills directory before reinstalling. Keep your projects in place.
- **Claude Code plugin** — use `/plugin marketplace update flow-takes`, then `/plugin update flow-takes@flow-takes`. Start a new session. Use `/plugin uninstall flow-takes@flow-takes` to remove it.
- **Global skills CLI** — run the following commands.

```sh
npx skills check flow-takes -g
npx skills update flow-takes -g
```

After updating the skill, stop the managed server, rerun `setup` and reload its extension. The skill pins the matching runtime revision.

To remove the global skills CLI install, stop the server, remove the extension and run `npx skills remove flow-takes -g`. The runtime and your project files stay on disk. The skills CLI [counts installs](https://skills.sh/docs/faq). Add `--no-telemetry` when installing to opt out.

[API guide](skills/flow-takes/references/local.md) · [Project commands](skills/flow-takes/references/project.md) · [Changes](CHANGELOG.md) · [Report a problem](https://github.com/Veer376/flow-takes/issues/new/choose) · [Contribute](CONTRIBUTING.md)

Made by [Aryaveer](https://github.com/Veer376). [Apache 2.0 skill](LICENSE). [Film and artwork credits](website/media/fox/credits.txt). Independent of Google.
