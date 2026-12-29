# Maintaining releases

Keep the setup prompt in the README and website identical. Review [Flow help](https://support.google.com/flow/), [credit guidance](https://support.google.com/flow/answer/16526234?hl=en) and [Flow Agent changes](https://github.com/Veer376/flow-agent/tree/flow-takes) when a new feature or server contract lands. Test the exact runtime commit, then update the pin in `scripts/runtime.py` inside the skill. Date any live verification and record exactly which operations and settings it covered. Keep untested claims explicit.

## Before tagging

1. Update `VERSION` in `skills/flow-takes/scripts/takes.py`, the version in `.claude-plugin/plugin.json` and the release notes in `CHANGELOG.md`. Include upgrade steps for changes to existing projects.
2. Run [the checks](../CONTRIBUTING.md). Validate the Claude Code plugin with `claude plugin validate . --profile directory`. Verify that a single skill is discovered with `npx -y skills add . --list --no-telemetry`.
3. Install into an empty test workspace. Run `setup` with a fresh `FLOW_TAKES_HOME`, check `doctor`, start `serve` with a test project and verify the extension and local API. Run the offline demo and review both versions of the second shot. Interrupt a download in the test harness and check the request count. Test existing projects after any journal changes.
4. For a live smoke test, get permission for the chosen account, project, uploads and cost. Check the actual quote. If a check is unavailable, record it as unverified and stop before submission. Never commit the resulting journal or personal media.
5. Merge only reviewed material. Wait for the matrix and Pages deployment on the release commit. Check mobile, keyboard, clipboard fallback, FAQ, demo film and offline example on the deployed site.

## Publish

Build from a clean checkout of the tested commit. Run these commands from the repository root.

```sh
python3 scripts/build_site.py
python3 scripts/package.py --asset build/site/media/island-mail.zip --asset build/site/media/flow-takes.mp4
(cd dist && shasum -a 256 -c SHA256SUMS)
```

The skill archive contains an explicit list of runtime files plus the license and notice. Keep that list in sync when changing the installed layout. The ZIP uses fixed metadata for reproducibility. Publish only the files listed in `dist/SHA256SUMS` and the checksum file itself. The manifest supports integrity checks and is not a digital signature.

Tag the exact commit with `vMAJOR.MINOR.PATCH`. Publish a GitHub release with the same tag, verified coverage, known limits and asset descriptions. The explicit `check-update` command follows GitHub's latest published release. The skills installer follows the repository branch.

## Verify delivery

Download the published assets into a fresh folder. Check every hash, extract the skill, run `doctor`, `demo`, `verify` and `check-update`. Test a remote skills install with telemetry disabled. Confirm that the offline sample contains four files, the board and license notices, with no journal. Link to [the interactive example](https://veer376.github.io/flow-takes/) and [the 15-second walkthrough](https://veer376.github.io/flow-takes/media/flow-takes.mp4) when sharing a release.

If a release fails, preserve the tag, document the affected versions and publish a patch. Avoid editing or replacing an already distributed ZIP.
