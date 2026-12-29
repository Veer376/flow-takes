# Set up Flow Takes

These steps are for the agent. Show one short instruction when the person needs to act. Skip checks already completed in this session.

## 1. Check the local tools

Use Python 3.10 or newer. Set `$SKILL` to the folder containing Flow Takes’ `SKILL.md` or substitute its absolute path throughout. In PowerShell use `$SKILL = "$HOME/.agents/skills/flow-takes"` and `python` if needed.

```sh
SKILL="$HOME/.agents/skills/flow-takes"
python3 "$SKILL/scripts/takes.py" doctor
```

For a local first run, use a fresh folder in the workspace.

```sh
python3 "$SKILL/scripts/takes.py" demo --out ./first-take
python3 "$SKILL/scripts/takes.py" status ./first-take
```

Link the board path returned by `demo`.

> Open the local board to compare the two versions of shot 02. These are bundled illustrations. Nothing went to Google and no credits were used.

Stop here for a demo. If they already have a compatible local service and explicitly want it, follow [Local service](local.md).

## 2. Prepare Chrome for a live task

Use [Browser Sense](https://github.com/Veer376/browser-sense) with Chrome and Node.js 20 or newer. If already installed, check it first.

```sh
python3 "$HOME/.agents/skills/browser-sense/scripts/pw.py" doctor --json
```

Use its actual path if different. If `setupDone` is true, skip installation. Use the command in `callItAs` in place of `pw` throughout, especially if another program owns that name. Check Google sign-in separately.

If Browser Sense is missing, explain the installation first. Browser Sense installs Microsoft’s Playwright CLI, a command launcher and media helpers in the user’s folders. Use the current agent’s ID after `-a`, such as `codex`, `claude-code` or `antigravity`. Respect the host’s installation and browser permissions. The skills installer has anonymous telemetry. Set `DISABLE_TELEMETRY=1` to opt out before installing.

```sh
npx -y skills add Veer376/browser-sense -g -y -a codex
python3 "$HOME/.agents/skills/browser-sense/scripts/pw.py" setup
```

Use the path the installer reports if it differs. For an incomplete installation, rerun the setup command alone. Repeat the doctor check. If Chrome or Node is missing, get permission before installing it.

## 3. Choose the browser

Reuse an authorized pairing when `browserMode` is `existing` and `extensionToken` is `configured`. Otherwise offer the choice once.

> Which Chrome should I use for Flow? A separate window starts signed out. Connecting your own Chrome lets me work where you’re signed in. The extension could read sign-in cookies across that whole profile. A dedicated Chrome profile limits access.

- **Separate window.** Use `pw open --headed` with the service URL. If Chrome is already paired, set `PW_BROWSER_MODE=standalone` for every command in a fresh session. A temporary session forgets sign-in when closed. If Google refuses sign-in, stop and offer the paired option.
- **Their own Chrome.** Only with consent, follow [Browser Sense pairing](https://github.com/Veer376/browser-sense/blob/main/skills/browser-sense/references/logins.md). Run `pw pair --install`. The person installs Microsoft’s Playwright Extension and copies its pairing token locally. While waiting, the command checks the clipboard. Never ask for the token in chat. `pw unpair` removes the pairing for every task.

Continue with [the browser workflow](browser.md). Setup alone never authorizes a file upload or generation.
