#!/usr/bin/env python3
"""Keep a local record of Google Flow shots, downloads and retakes."""

import argparse
import json
import os
import re
import sqlite3
import ssl
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from exports import baseline, inspect_media, wait_for_download
from local_flow import LocalFlow
from project import Project

VERSION = "0.1.0"
KINDS = ("image", "video", "music", "layers", "svg", "upload")
ASSETS = Path(__file__).resolve().parent.parent / "assets"


def _emit(data, *, error=False):
    print(json.dumps(data, ensure_ascii=sys.stdout.encoding.lower() != "utf-8", indent=2),
          file=sys.stderr if error else sys.stdout)


def _path(raw):
    return str(Path(raw).expanduser().absolute())


def _spec(args):
    inputs = {}
    for role in ("start", "end", "source"):
        raw = getattr(args, role)
        if raw:
            inputs[role] = _path(raw)
    if args.ref:
        inputs["refs"] = [_path(r) for r in args.ref]
    options = {k: v for k, v in vars(args).items() if v is not None and
               k in {"aspect", "duration", "model", "seed", "ref_ids", "source_id",
                     "start_id", "end_id", "edit_id", "loop"}}
    if args.via != "local" and any(k.endswith(("_ids", "_id")) for k in options):
        raise ValueError("Media IDs are for --via local. In the browser use files or the project picker.")
    kind = args.kind
    if kind in {"image", "music", "video", "svg"} and not args.prompt.strip():
        raise ValueError(f"Provide a prompt for {kind}.")
    if args.duration is not None and args.duration < 1:
        raise ValueError("Duration must be positive.")
    if args.seed is not None and not 0 <= args.seed <= 4294967295:
        raise ValueError("Use an unsigned 32-bit seed.")
    fields = set(inputs) | set(options)
    refs = {"refs", "ref_ids"}
    allowed = {
        "image": {"aspect", "model", "seed"} | refs,
        "video": {"start", "start_id", "end", "end_id", "source", "edit_id", "source_id",
                  "duration", "aspect", "model", "seed"} | refs,
        "music": {"model", "duration", "seed", "loop"},
        "svg": {"source", "source_id", "aspect"} | refs,
        "layers": {"source", "source_id"},
        "upload": {"source"},
    }
    if fields - allowed[kind]:
        raise ValueError(f"Unexpected {kind} options: {sorted(fields - allowed[kind])}")
    for pair in ({"start", "start_id"}, {"end", "end_id"}, {"source", "edit_id", "source_id"}):
        if len(fields & pair) > 1:
            raise ValueError("Use either a file or one ID for the same input.")
    if kind in {"layers", "upload"} and not fields & {"source", "source_id"}:
        raise ValueError("This action requires a source.")
    if kind == "video":
        first = fields & {"start", "start_id"}
        if fields & {"end", "end_id"} and not first:
            raise ValueError("An end frame needs a start frame.")
        if first and fields & (refs | {"source", "source_id", "edit_id"}):
            raise ValueError("A start frame cannot be combined with video editing or references.")
    return {"kind": kind, "prompt": args.prompt, "inputs": inputs, "options": options,
            "via": args.via}


def _brief(project, row):
    result = {k: row[k] for k in ("name", "rev", "state", "credits", "max_credits",
                                  "job_id", "media_ids", "label", "started") if k in row}
    result.update(kind=row["spec"]["kind"], via=row["spec"]["via"],
                  files=[str(project.root / f["path"]) for f in row["files"]])
    if row["state"] == "started":
        result["next"] = "Check the existing job. Do not submit again."
    elif row["state"] == "ready":
        result["next"] = "Recover or save this take. Do not regenerate."
    if any(f.get("hybrid") for f in row["files"]):
        result["hybrid"] = True
    return result


def _deliver(project, row, client, items=None):
    if row["spec"]["kind"] == "upload":
        if not row.get("media_ids"):
            raise ValueError("Upload returned no media ID. Check the server history.")
        return project.finish_upload(row, row["media_ids"][0])
    if items is None and (not row.get("media_ids") or len(row["media_ids"]) != row["outputs"]):
        raise ValueError("Missing media IDs. Find the existing export and use save.")
    with tempfile.TemporaryDirectory(prefix="flow-takes-") as folder:
        files = []
        for index in range(row["outputs"]):
            target = Path(folder) / str(index)
            if items is not None:
                client.download(items[index], target)
            else:
                client.recover(row["media_ids"][index], target)
            files.append(target)
        return project.save(row, files)


def _local(project, row, args):
    if row["spec"]["via"] != "local":
        raise ValueError("Only jobs planned with --via local use this adapter.")
    client = LocalFlow()
    if args.command == "run":
        LocalFlow.validate(row["spec"])
        if args.wait < 0:
            raise ValueError("Wait must be nonnegative.")
        if row["state"] != "planned":
            raise ValueError("This take already started. Use status or resume. No new submission.")
        status = client.status()
        if status.get("extension_connected") and status.get("has_flow_key") and status.get("client_count") != 1:
            raise ValueError("The server must confirm exactly one connected client. Check doctor --local.")
        if not status.get("ready"):
            raise ValueError("The local server has no ready Flow session.")
        if args.credits > 0 and (status.get("credits") is None or status["credits"] < args.credits):
            raise ValueError("The server cannot confirm enough credits for this quote.")
        if row["spec"]["kind"] == "video" and args.credits == 0:
            raise ValueError("Verify the current video quote. Local video requires a positive estimate.")
        row = project.start(row, "local", args.credits, args.max_credits)
        result = client.submit(row["spec"], row["id"])
    elif row["state"] == "ready":
        return _deliver(project, row, client)
    elif row["state"] == "started" and row.get("job_id"):
        result = client.poll(row["job_id"])
    else:
        raise ValueError("No resumable local job. Check history and use save if it completed.")
    deadline = time.monotonic() + args.wait
    while True:
        job = result.get("job_id") or row.get("job_id")
        if job and not row.get("job_id"):
            row = project.update(row, {"started"}, job_id=job)
        if result["status"] == "failed":
            project.update(row, {"started"}, state="failed")
            raise RuntimeError(result.get("error") or "Generation failed. Check server history.")
        if result["status"] == "succeeded":
            items = result["items"]
            if not items:
                raise ValueError("No outputs returned. Check server history before any retake.")
            ids = [i["media_id"] for i in items if i.get("media_id")]
            row = project.update(row, {"started"}, state="ready", media_ids=ids, outputs=len(items))
            return _deliver(project, row, client, items)
        if result["status"] != "processing" or not job:
            raise ValueError("Cannot track this job. Check history before any retake.")
        if time.monotonic() >= deadline:
            return row
        time.sleep(min(3, max(0, deadline - time.monotonic())))
        result = client.poll(job)


def _import(project, name, kind, paths, retake, via="import"):
    if not paths or (kind not in ("music", "layers") and len(paths) != 1):
        raise ValueError("Import one file per take, or several PNG layers or music variations.")
    for raw in paths:
        inspect_media(Path(raw).expanduser(), kind)
    row = project.plan(name, {"kind": kind, "via": via, "inputs": {}, "options": {},
                              "prompt": ""}, retake=retake)
    return project.save(project.start(row, via, 0, 0), paths)


def _demo(project):
    from board import render
    if project.rows():
        raise ValueError("Choose a fresh demo folder. Existing work is unchanged.")
    for filename, shot in (("harbor", "01-harbor"), ("flight", "02-flight"),
                           ("island", "03-island"), ("night", "02-flight")):
        _import(project, shot, "svg", [ASSETS / (filename + ".svg")],
                filename == "night", via="demo")
    return {"board": str(render(project)), **project.verify(),
            "example": "Bundled illustrations. Only shot 02 has a second take. No network or credits."}


def _doctor(local):
    result = {"version": VERSION, "python": sys.version.split()[0], "offline_ready": True}
    if local:
        result["local"] = LocalFlow().status()
    else:
        path = next((p for p in (Path.home() / ".local/bin" / (name + suffix)
                    for name in ("pw", "browser-sense") for suffix in ("", ".exe"))
                     if p.is_file()), None)
        result["browser_sense"] = str(path) if path else None
        result["next"] = ("The demo works offline. For live work, " +
                          ("run the Browser Sense doctor and check the selected account in Flow."
                           if path else "see references/setup.md to connect a browser."))
    return result


def _version_check():
    url = "https://api.github.com/repos/Veer376/flow-takes/releases/latest"
    req = urllib.request.Request(url, headers={"User-Agent": f"flow-takes/{VERSION}"})
    context = ssl.create_default_context()
    # Some python.org macOS installations ship without a populated OpenSSL trust store.
    if (sys.platform == "darwin" and not context.cert_store_stats()["x509_ca"]
            and not (os.getenv("SSL_CERT_FILE") or os.getenv("SSL_CERT_DIR"))
            and Path("/etc/ssl/cert.pem").is_file()):
        context.load_verify_locations(cafile="/etc/ssl/cert.pem")
    with urllib.request.urlopen(req, timeout=10, context=context) as r:
        tag = json.loads(r.read(250000))["tag_name"]
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise ValueError("Unexpected release version")
    return {"installed": VERSION, "latest": tag[1:],
            "update_available": tuple(map(int, tag[1:].split("."))) > tuple(map(int, VERSION.split("."))),
            "release": f"https://github.com/Veer376/flow-takes/releases/tag/{tag}"}


def main(args):
    cmd = args.command
    if cmd == "doctor":
        return _doctor(args.local)
    if cmd == "check-update":
        return _version_check()
    if cmd == "history":
        return {"items": LocalFlow().history(limit=args.limit)}
    if cmd == "inspect":
        return inspect_media(Path(args.file).expanduser(), args.kind)
    creating = cmd in {"demo", "plan", "import"}
    project = Project(args.out if creating else args.project, create=creating)
    if cmd == "demo":
        return _demo(project)
    if cmd == "board":
        from board import render
        return {"board": str(render(project))}
    if cmd == "verify":
        return project.verify()
    if cmd == "status":
        return {"project": str(project.root), "takes": [_brief(project, r) for r in project.rows()]}
    if cmd == "plan":
        spec = _spec(args)
        if spec["via"] == "local":
            LocalFlow.validate(spec)
        row = project.plan(args.name, spec, retake=args.retake)
        return {**_brief(project, row), "request": spec, "submitted": False}
    if cmd == "import":
        return _brief(project, _import(project, args.name, args.kind, args.files, args.retake))
    row = project.get(args.name)
    if cmd == "show":
        receipt = {key: row[key] for key in ("destination", "settings") if key in row}
        return {**_brief(project, row), **receipt, "request": row["spec"], "details": row["files"]}
    if cmd == "start":
        row = project.start(row, "browser", args.credits, args.max_credits,
                            destination=args.destination, settings=args.settings)
    elif cmd == "finish-upload":
        row = project.finish_upload(row, args.label)
    elif cmd == "abandon":
        row = project.update(row, {"planned", "started", "ready"}, state="abandoned")
    elif cmd == "save":
        row = project.save(row, args.files)
    elif cmd == "watch":
        if row["state"] not in ("started", "ready"):
            raise ValueError("Start a take before watching for its download.")
        directory = Path(args.dir).expanduser()
        before = baseline(directory)
        print("Watching now. Download one file.", file=sys.stderr, flush=True)
        candidate = wait_for_download(directory, before, row["spec"]["kind"], args.timeout)
        return {"candidate": _path(candidate), "saved": False,
                "next": "Check that it belongs to this shot, then use save."}
    elif cmd in ("run", "resume"):
        row = _local(project, row, args)
    return _brief(project, row)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", action="version", version=VERSION)
    subs = p.add_subparsers(dest="command", required=True)
    subs.add_parser("doctor", help="Show tools without opening Chrome").add_argument(
        "--local", action="store_true", help="Query the optional local server instead")
    subs.add_parser("check-update", help="Check GitHub for a newer release, without installing")
    subs.add_parser("history", help="Read local server history").add_argument(
        "--limit", type=int, default=10, choices=range(1, 101), metavar="N")
    sub = subs.add_parser("inspect", help="Check one exported file")
    sub.add_argument("kind", choices=KINDS)
    sub.add_argument("file")
    subs.add_parser("demo", help="Make a sample project offline").add_argument("--out", required=True)
    for cmd, helptext in (("plan", "Prepare an unsent request"), ("import", "Add a local file")):
        sub = subs.add_parser(cmd, help=helptext)
        sub.add_argument("kind", choices=KINDS if cmd == "plan" else KINDS[:-1])
        sub.add_argument("--out", required=True, metavar="PROJECT")
        sub.add_argument("--name", required=True)
        sub.add_argument("--retake", action="store_true", help="Keep the previous version")
        if cmd == "import":
            sub.add_argument("files", nargs="+")
            continue
        sub.add_argument("--via", choices=("browser", "local"), default="browser")
        sub.add_argument("--prompt", default="")
        sub.add_argument("--ref", action="append", help="Repeat for multiple references")
        sub.add_argument("--ref-id", action="append", dest="ref_ids")
        for flag in ("start", "end", "source", "model", "aspect", "start-id", "end-id", "source-id", "edit-id"):
            sub.add_argument("--" + flag)
        sub.add_argument("--duration", type=int)
        sub.add_argument("--seed", type=int)
        sub.add_argument("--loop", action="store_true", default=None, help="Request a music loop")
    for cmd, helptext in (
        ("status", "List every take"), ("show", "Show the current take and request"),
        ("board", "Build a private HTML review page"), ("verify", "Check saved files against the journal"),
        ("start", "Record approved browser work before you submit in Flow"),
        ("watch", "Observe a download without saving it"), ("save", "Validate and store an export"),
        ("finish-upload", "Record a confirmed upload"), ("abandon", "Close this attempt locally without cancelling a job"),
        ("run", "Submit once to your local server"), ("resume", "Poll or recover a local job without submitting"),
    ):
        sub = subs.add_parser(cmd, help=helptext)
        sub.add_argument("project")
        if cmd not in ("status", "board", "verify"):
            sub.add_argument("name")
        if cmd == "start":
            sub.add_argument("--destination", help="Private project or chat label without account details")
            sub.add_argument("--settings", help="Visible model, count, duration and resolution for recovery")
        if cmd in ("start", "run"):
            sub.add_argument("--credits", type=int, required=True, help="Current total quote for this take")
            sub.add_argument("--max-credits", type=int, required=True, help="Approved limit for this quote")
        if cmd in ("run", "resume"):
            sub.add_argument("--wait", type=int, default=0, metavar="SECONDS", help="Poll for at most this long")
        if cmd == "save":
            sub.add_argument("files", nargs="+")
        if cmd == "finish-upload":
            sub.add_argument("--label", required=True)
        if cmd == "watch":
            sub.add_argument("--dir", required=True)
            sub.add_argument("--timeout", type=int, default=120)
    return p


if __name__ == "__main__":
    args = parser().parse_args()
    try:
        _emit(main(args))
    except (OSError, ValueError, RuntimeError, KeyError, sqlite3.Error) as exc:
        error = {"error": str(exc)}
        if args.command == "plan":
            error.update(submitted=False, next=(
                "This request is still a draft. No submission was made. "
                "Check any existing takes and correct the request before planning again."))
        elif args.command in ("save", "watch", "finish-upload"):
            error["next"] = "Check status and recover the existing result. Do not generate again."
        elif args.command in ("start", "run", "resume"):
            error["next"] = "Check status before a retry. Never submit a started take again."
        _emit(error, error=True)
        sys.exit(1)
