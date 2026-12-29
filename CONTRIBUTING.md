# Working on Flow Takes

The installed skill lives in [skills/flow-takes](skills/flow-takes/). Edit the canonical source there. The website build copies the illustrations and creates the review board by running the same command users run. Generated folders stay out of Git.

## Check a change

Use Python 3.10+ from the repository root. The skill and its unit tests need no pip dependencies. Tests use temporary folders and an isolated loopback server. No sign-in or generation is required.

```sh
python3 -m unittest discover -s tests -v
python3 scripts/build_site.py
python3 scripts/package.py
```

## Check the Flow Agent API offline

Use the Python environment that has the Flow Agent dependencies. For a runtime already installed with `takes.py setup`, run the following from this checkout.

```sh
FLOW_HOME="${FLOW_TAKES_HOME:-$HOME/.local/share/flow-takes}"
REVISION="$(git -C "$FLOW_HOME/runtime" rev-parse HEAD)"
"$FLOW_HOME/envs/$REVISION/bin/python" -I -B scripts/test_flow_agent.py --backend "$FLOW_HOME/runtime/flow-agent"
```

On Windows use the environment's `Scripts\python.exe`. To check a release, extract its ZIP and append `--cli /path/to/flow-takes/scripts/takes.py`. The backend must be a clean checkout without `.env`, `config.env` or `media-id.js` in its package directory.

The test starts the real API and a media fixture server on two temporary loopback ports. A simulated extension supplies provider responses for all six operations. It checks credit limits, authentication, retakes, history, recovery and exported files without Chrome, Google sign-in or spending credits.

## Check the website

For website tests, install Playwright in a development environment and have Chrome available. Test the same site under a subpath and with the network disabled for the offline board.

```sh
python3 -m pip install playwright==1.62.0 ruff==0.17.6
ruff check --isolated --target-version py310 --select E4,E7,E9,F,I skills/ scripts/ tests/
python3 scripts/test_site.py
python3 -m http.server 8774 --bind 127.0.0.1 --directory build/site
```

Open [the preview](http://127.0.0.1:8774/). For a change to the artwork or interaction, `python3 scripts/capture.py` rebuilds the distribution images and silent film using Chrome, cwebp, img2webp and ffmpeg. Rebuild the site afterwards.

## Review a change

- Reproduce the problem using a small, original fixture. Cover the failure and its recovery. Preserve prior takes.
- Keep provider-specific steps in the relevant guide. Verify dated behavior against linked service documentation. Never assume a price, force a model fallback or repeat an uncertain submission.
- Avoid sign-in shortcuts, credential collection and use of unapproved service endpoints. Keep generation on the authenticated Flow Agent API and keep offline planning independent of the server.
- Do not commit personal work, account data, recordings of signed-in sessions or project journals. Submit changes you can license under Apache 2.0.

For release checks and distribution, use the [maintainer guide](docs/releases.md). Report vulnerabilities [privately](SECURITY.md).
