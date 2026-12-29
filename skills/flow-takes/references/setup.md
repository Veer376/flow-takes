# Set up Flow Takes

`$SKILL` is the folder containing `SKILL.md`. Use the path reported by the installer. On Windows use PowerShell and `python` when needed. Give the person only the step they need to perform at that moment.

## Check first

```sh
SKILL="$HOME/.agents/skills/flow-takes"
python3 "$SKILL/scripts/takes.py" doctor
```

For a demo only, use `demo --out ./first-take` in a fresh folder and open the returned board. The demo, file checks, imports and planning work offline with Python 3.10+. Stop here for those tasks.

For generation, first check `python3 "$SKILL/scripts/takes.py" status`. It reads the local service and credit balance. If the person already operates a compatible, trusted Flow Agent with the intended project and one connected account, reuse it. Check their permission before replacing or stopping any existing service.

## Install the runtime

On a fresh machine use Git and [uv](https://docs.astral.sh/uv/getting-started/installation/). The following explicit command installs the [Flow Agent runtime](https://github.com/Veer376/flow-agent/tree/flow-takes) at the commit pinned by this skill. It downloads the source and installs locked dependencies in a dedicated environment. It leaves system Python, login items and existing extensions alone.

```sh
python3 "$SKILL/scripts/takes.py" setup
```

The default directory is `~/.local/share/flow-takes`. Set `FLOW_TAKES_HOME` to another absolute, private folder before setup to change it. Use the same folder for every command. If port 8001 is already used, set `FLOW_TAKES_PORT` to an available local port from 1024 to 65535 before the first `setup`. The connector and client remember it. `doctor` reports the port.

## Connect one account

1. In Chrome, open `chrome://extensions`, enable **Developer mode**, choose **Load unpacked** and select the exact `extension` folder printed by setup. It ends in `runtime/flow-extension`. Use a dedicated profile with the intended account. Only that profile should have this connector enabled.
2. Have the person sign in to [Google Flow](https://flow.google.com/) and open the project they want to use. The project UUID is the hyphenated identifier in the project URL. For music, also sign in to [Flow Music](https://www.flowmusic.app/) in that profile. Never collect passwords, browser credentials or one-time codes.
3. Replace `PROJECT_UUID` with that identifier and run the server in a persistent terminal. It stays in the foreground. Keep Chrome open.

```sh
python3 "$SKILL/scripts/takes.py" serve --project-id PROJECT_UUID
```

In another terminal with the same skill path, check readiness.

```sh
python3 "$SKILL/scripts/takes.py" status
```

Continue with [generation](local.md) when `ready` is true and the chosen account and project match. Setup never authorizes an upload or a generation.

## Diagnose the first failed check

| Observation | Action |
| --- | --- |
| Server unreachable | Start the installed runtime. If the port reported by `doctor` is occupied, identify the existing service before continuing. |
| Extension disconnected | Check Chrome, the exact unpacked folder and the extension's connection. Reload after a runtime update. |
| Session unavailable | Sign in to the intended Flow account and check again. Resolve any challenge yourself. |
| More than one client | Disconnect the other profiles. Never guess which account to charge. |
| Unauthorized or balance unavailable | Check the runtime and its matching local key. An unknown balance is not zero. |
| Operation missing | Check the installed pin. Older Flow Agent builds can lack music, layers or SVG. |

The launcher binds to loopback, by default `127.0.0.1:8001`. Setup pairs the unpacked extension to this installation. Keep its `pairing.json` private. The managed client verifies the local listener and reads `server.key` automatically. For an existing compatible server, set `FLOW_TAKES_URL` to its loopback origin and, if protected, `FLOW_TAKES_KEY` to its local server key via the environment. Keep credentials out of prompts and command history.

## Update or disconnect

Stop the foreground service with Ctrl+C before switching projects or updating. Update the skill using its installer, run `setup` again and reload the extension in Chrome. Run `serve` with the selected project again and check `status`. If setup detects a modified runtime, preserve the changes before updating.

To disconnect, stop the server and disable or remove the extension. Removing the agent skill leaves the runtime, generated files and projects on disk. Preserve any needed exports before removing those separately.
