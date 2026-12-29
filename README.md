<p align="center"><a href="https://veer376.github.io/flow-takes/"><picture><source media="(prefers-reduced-motion: reduce)" srcset=".github/readme/poster.webp"><img src=".github/readme/takes.webp" width="100%" alt="Flow Takes. Keep the good takes. A red mail plane flies over a bay by day, then by moonlight. Only the middle shot changes."></picture></a></p>

<p align="center"><b>Use Google Flow from Codex or Claude Code. Redo one shot and keep every version.</b><br>Free, open source and in public preview.</p>
<p align="center"><a href="https://veer376.github.io/flow-takes/">Try the demo</a> &nbsp;·&nbsp; <a href="#installation">Install</a> &nbsp;·&nbsp; <a href="https://veer376.github.io/flow-takes/media/flow-takes.mp4">Watch in 15 seconds</a> &nbsp;·&nbsp; <a href="https://github.com/Veer376/flow-takes/releases/latest">Latest release</a></p>

## Try a retake

> “Make just the flight a night scene. Keep the harbor and the island as they are.”

[Open Island mail](https://veer376.github.io/flow-takes/) and press **Retake 02 at night**. Then open the [review board](https://veer376.github.io/flow-takes/example/takes.html) and expand **Compare with take 01**. The two files live side by side. Your agent can do the same with your own exports.

The [downloadable example](https://veer376.github.io/flow-takes/media/island-mail.zip) uses four original illustrations bundled with the skill. It works offline without a Google account or credits.

## Installation

Paste this into your agent.

```text
Install Flow Takes for yourself and show me its offline demo.
npx -y skills add Veer376/flow-takes -g -y --skill flow-takes
Follow the skill’s references/setup.md. Stop after the demo.
Don’t sign in, upload anything or spend credits.
```

Use Python 3.10+ and Node.js 20+ for this installer. The offline skill needs only Python. Open a new agent session if the skill hasn't appeared yet.

<details>
<summary>Install from a terminal, as a Claude Code plugin or from a ZIP</summary>

Choose one route. For a single agent use one of these commands.

```sh
npx -y skills add Veer376/flow-takes -g -y -a codex --skill flow-takes
npx -y skills add Veer376/flow-takes -g -y -a claude-code --skill flow-takes
```

For the Claude Code plugin, run these inside Claude Code.

```text
/plugin marketplace add Veer376/flow-takes
/plugin install flow-takes@flow-takes
```

For a manual install, download the **flow-takes-v…zip** asset and **SHA256SUMS** from the [release](https://github.com/Veer376/flow-takes/releases/latest). Compare its SHA-256 with the matching line in the manifest. Extract the enclosed `flow-takes` folder into `~/.agents/skills/` for Codex or `~/.claude/skills/` for Claude Code.

To run the demo directly, use the path reported by the installer.

```sh
SKILL="$HOME/.agents/skills/flow-takes"
python3 "$SKILL/scripts/takes.py" doctor
python3 "$SKILL/scripts/takes.py" demo --out ./first-take
```

On Windows use PowerShell and `python` if needed.

```powershell
$SKILL = "$HOME/.agents/skills/flow-takes"
python "$SKILL/scripts/takes.py" demo --out ./first-take
```

Open `first-take/takes.html` in your browser. Choose a fresh folder for another demo.

</details>

## Make something

For live creation, ask your agent to [set up Browser Sense](skills/flow-takes/references/setup.md) for Google Flow. You need a permitted account, Chrome and access to the feature you request. You sign in yourself. The agent operates Flow's visible controls. The Python helper records each attempt and validates the files.

| Try asking | What to expect |
| --- | --- |
| “Use my kettle photo as the first frame. Keep the camera still and let steam curl out. Show me the quote first.” | A video plan with the exact input. Check the model, duration and cost before generation. |
| “Redo only the label on the bottle. Save it as another take of `cover`.” | A new folder for the revision. The previous export stays in place. |
| “Separate this poster into PNG layers for animation.” | A check for distinct, equally sized layers. [Image Extract and SVG Editor](https://support.google.com/flow/answer/16729550?hl=en) require eligible subscriptions. |
| “Make an instrumental in Flow Music. Keep both arrangements if it returns two.” | A local audio player for each saved track. |
| “The download stopped. Find the result I already paid for.” | Your agent checks the existing project and receipt before attempting another download. |

**Already have the files?** [Import them locally](skills/flow-takes/references/project.md) and build a board. This works without Chrome or a network. If you operate a compatible server, there's also an [optional loopback client](skills/flow-takes/references/local.md). No server or extension ships in the skill.

## Verification

The [test suite](https://github.com/Veer376/flow-takes/actions/workflows/checks.yml) covers shot history, concurrent attempts, credit checks, failed downloads, format validation, local API recovery and the extracted release ZIP. The browser tests check the demo on desktop and mobile and open the board offline.

**Preview limits.** The six local operations are tested against a simulated server. Live Google generation hasn't been verified for this release. Access, pricing and menus change. Check the [current quote](https://support.google.com/flow/answer/16526234?hl=en) before submitting. The skill compares the entered quote with your approved limit. It cannot control Google's billing. A file check verifies structure and hashes. Review the creative result yourself.

**Privacy.** Flow receives prompts and media you submit to it. Your agent provider may receive the content it sees. Connecting an existing Chrome profile gives the browser extension broad access. Consider a separate profile. Keep the private journal and source files out of public repositories. [Permissions and reporting](SECURITY.md)

## Stay up to date

For an install through the skills CLI, check for changes, update or remove just this skill.

```sh
npx skills check flow-takes -g
npx skills update flow-takes -g
npx skills remove flow-takes -g
```

The skills CLI [counts installs](https://skills.sh/docs/faq). Add `--no-telemetry` when installing to opt out. Flow Takes has no background updater. `python3 "$SKILL/scripts/takes.py" check-update` checks published versions on GitHub. For manual installs replace only the skill folder. Your projects and Browser Sense are separate.

[Browser guide](skills/flow-takes/references/browser.md) · [Project commands](skills/flow-takes/references/project.md) · [Changes](CHANGELOG.md) · [Report a problem](https://github.com/Veer376/flow-takes/issues/new/choose) · [Contribute](CONTRIBUTING.md)

Made by [Aryaveer](https://github.com/Veer376). [Apache 2.0](LICENSE). Independent of Google.
