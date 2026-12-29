#!/usr/bin/env python3
"""Create media programmatically with Flow Agent and your Google Flow credits."""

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

VERSION = "0.2.0"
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
                     "start_id", "end_id", "edit_id", "loop", "count"}}
    if args.via != "local" and any(k.endswith(("_ids", "_id")) for k in options):
        raise ValueError("Media IDs require the Flow Agent API.")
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
        "image": {"aspect", "model", "seed", "count"} | refs,
        "video": {"start", "start_id", "end", "end_id", "source", "edit_id", "source_id",
                  "duration", "aspect", "model", "seed", "count"} | refs,
        "music": {"model", "duration", "seed", "loop", "count"},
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
                                  "job_id", "media_ids", "label", "started", "unquoted", "outputs") if k in row}
    result.update(kind=row["spec"]["kind"], via=row["spec"]["via"],
                  files=[str(project.root / f["path"]) for f in row["files"]])
    if row["spec"]["kind"] in ("image", "video", "music") and row.get("outputs"):
        requested = row["spec"]["options"].get("count", 1)
        if requested != row["outputs"]:
            result["requested"] = requested
            result["notice"] = (f"Flow returned {row['outputs']} of {requested} requested outputs. "
                                "Review this take before requesting more.")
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
    if items is None:
        # Persist only validated local download paths or IDs, never signed links or inline data.
        items = row.get("downloads") or [{"media_id": mid} for mid in row.get("media_ids", [])]
        if len(items) != row["outputs"] or not all(items):
            raise ValueError("Missing download references. Find the existing export and use save.")
    with tempfile.TemporaryDirectory(prefix="flow-takes-") as folder:
        files = []
        for index in range(row["outputs"]):
            target = Path(folder) / str(index)
            item = items[index]
            if "media_id" in item and len(item) == 1:
                client.recover(item["media_id"], target)
            else:
                client.download(item, target)
            files.append(target)
        return project.save(row, files)


def _local(project, row, args):
    if row["spec"]["via"] != "local":
        raise ValueError("This take was recorded outside the Flow Agent API. Check its original receipt.")
    client = LocalFlow()
    if args.command in ("run", "create"):
        LocalFlow.validate(row["spec"])
        if row["state"] != "planned":
            raise ValueError("This take already started. Use status or resume. No new submission.")
        status = client.status()
        if status.get("extension_connected") and status.get("has_flow_key") and status.get("client_count") != 1:
            raise ValueError("The server must confirm exactly one connected client. Check doctor --local.")
        if not status.get("ready"):
            raise ValueError("The local server has no ready Flow session.")
        if args.credits and (status.get("credits") is None or status["credits"] < args.credits):
            raise ValueError("The server cannot confirm enough credits for this quote.")
        if row["spec"]["kind"] == "video" and args.credits == 0:
            raise ValueError("Verify the current video quote. Local video requires a positive estimate.")
        row = project.start(row, "local", args.credits, args.max_credits, unquoted=args.allow_unquoted)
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
            downloads = [{k: item[k] for k in ("media_id", "url") if k in item} for item in items]
            row = project.update(row, {"started"}, state="ready", media_ids=ids,
                                 downloads=downloads, outputs=len(items))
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


def _connection():
    info = LocalFlow().status()
    if not info["extension_connected"]:
        info["next"] = "Open Chrome and load the matching Flow Agent extension. See references/setup.md."
    elif not info["has_flow_key"]:
        info["next"] = "Sign in to Flow in the connected profile, then run status again."
    elif info["client_count"] != 1:
        info["next"] = "Check the server key and keep only the intended Flow Agent client connected."
    elif not info["ready"]:
        info["next"] = "Wait for Flow Agent to be ready, then run status."
    return info


def _doctor(local):
    from runtime import installation
    result = {"version": VERSION, "python": sys.version.split()[0], "offline_ready": True,
              "flow_agent": installation()}
    if local:
        result["local"] = _connection()
    return result


def _check_submission(args):
    if args.wait < 0:
        raise ValueError("Wait must be nonnegative.")
    if args.command == "resume":
        return
    if args.allow_unquoted:
        if args.credits is not None or args.max_credits is not None:
            raise ValueError("Do not mix --allow-unquoted with a quoted amount or a credit limit.")
    elif args.credits is None or args.max_credits is None:
        raise ValueError("Supply --credits and --max-credits for the whole request. "
                         "Use --allow-unquoted only for an expressly approved request without a price cap.")
    elif args.credits < 0 or args.credits > args.max_credits:
        raise ValueError("The quoted cost exceeds the approved limit or is invalid.")


def _approval_flags(sub, *, wait=0):
    sub.add_argument("--credits", type=int, help="Total credit estimate for the request, including all outputs")
    sub.add_argument("--max-credits", type=int, help="Approved limit on the estimate, not a billing cap")
    sub.add_argument("--allow-unquoted", action="store_true",
                     help="Authorize this one request with unknown charges and no price cap")
    sub.add_argument("--wait", type=int, default=wait, metavar="SECONDS", help="How long to poll an existing job")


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
    if cmd == "setup":
        from runtime import setup
        return setup()
    if cmd == "serve":
        from runtime import serve
        return serve(args.project_id)
    if cmd == "status" and args.project is None:
        return _connection()
    if cmd in ("run", "create", "resume"):
        _check_submission(args)
    if cmd == "history":
        return {"items": LocalFlow().history(limit=args.limit, kind=args.type)}
    if cmd == "inspect":
        return inspect_media(Path(args.file).expanduser(), args.kind)
    creating = cmd in {"demo", "plan", "create", "import"}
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
    if cmd in ("plan", "create"):
        spec = _spec(args)
        if spec["via"] == "local":
            LocalFlow.validate(spec)
        row = project.plan(args.name, spec, retake=args.retake)
        if cmd == "create":
            return _brief(project, _local(project, row, args))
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
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--version", action="version", version=VERSION)
    subs = p.add_subparsers(dest="command", required=True)
    subs.add_parser("doctor", help="Check installation offline").add_argument(
        "--local", action="store_true", help="Also check Flow Agent and your credit balance")
    subs.add_parser("setup", help="Install the pinned Flow Agent runtime and extension using git and uv")
    subs.add_parser("serve", help="Run the installed Flow Agent on loopback in this terminal").add_argument(
        "--project-id", required=True, help="The project UUID from your Flow project URL")
    subs.add_parser("check-update", help="Check GitHub for a newer release, without installing")
    history = subs.add_parser("history", help="List recent Flow Agent results by media ID")
    history.add_argument("--limit", type=int, default=10, choices=range(1, 101), metavar="N")
    history.add_argument("--type", choices=("image", "video", "music", "audio", "svg", "all"))
    sub = subs.add_parser("inspect", help="Check one exported file")
    sub.add_argument("kind", choices=KINDS)
    sub.add_argument("file")
    subs.add_parser("demo", help="Make a sample project offline").add_argument("--out", required=True)
    for cmd, helptext in (("create", "Send one approved request through Flow Agent and save its results"),
                          ("plan", "Prepare an unsent request"), ("import", "Add a local file")):
        sub = subs.add_parser(cmd, help=helptext, allow_abbrev=False)
        sub.add_argument("kind", choices=KINDS[:-1] if cmd == "import" else KINDS)
        sub.add_argument("--out", required=True, metavar="PROJECT")
        sub.add_argument("--name", required=True)
        sub.add_argument("--retake", action="store_true", help="Keep the previous version")
        if cmd == "import":
            sub.add_argument("files", nargs="+")
            continue
        if cmd == "plan":
            # Keep v0.1 manual receipts readable. No agent workflow automates page controls.
            sub.add_argument("--via", choices=("local", "browser"), default="local", help=argparse.SUPPRESS)
        else:
            sub.set_defaults(via="local")
            _approval_flags(sub, wait=300)
        sub.add_argument("--count", "-n", type=int, help="Requested image, video or music outputs")
        sub.add_argument("--prompt", default="")
        sub.add_argument("--ref", action="append", help="Repeat for multiple references")
        sub.add_argument("--ref-id", action="append", dest="ref_ids")
        for flag in ("start", "end", "source", "model", "aspect", "start-id", "end-id", "source-id", "edit-id"):
            sub.add_argument("--" + flag)
        sub.add_argument("--duration", type=int)
        sub.add_argument("--seed", type=int)
        sub.add_argument("--loop", action="store_true", default=None, help="Request a music loop")
    for cmd, helptext in (
        ("status", "Check Flow Agent and credits, or list takes in a local project"), ("show", "Show the current take and request"),
        ("board", "Build a private HTML review page"), ("verify", "Check saved files against the journal"),
        ("start", "Record an external action for a legacy manual plan"),
        ("watch", "Observe a download without saving it"), ("save", "Validate and store an export"),
        ("finish-upload", "Record a confirmed upload"), ("abandon", "Close this attempt locally without cancelling a job"),
        ("run", "Submit a planned take to Flow Agent"), ("resume", "Poll or recover a local job without submitting"),
    ):
        sub = subs.add_parser(cmd, help=helptext, allow_abbrev=False)
        sub.add_argument("project", nargs="?" if cmd == "status" else None)
        if cmd not in ("status", "board", "verify"):
            sub.add_argument("name")
        if cmd == "start":
            sub.add_argument("--destination", help="Private project or chat label without account details")
            sub.add_argument("--settings", help="Visible model, count, duration and resolution for recovery")
        if cmd == "start":
            sub.add_argument("--credits", type=int, required=True, help="Current total quote for this take")
            sub.add_argument("--max-credits", type=int, required=True, help="Approved limit for this quote")
        if cmd == "run":
            _approval_flags(sub)
        if cmd == "resume":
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
        elif args.command in ("start", "run", "resume", "create"):
            error["next"] = "Check status before a retry. Never submit a started take again."
        _emit(error, error=True)
        sys.exit(1)
