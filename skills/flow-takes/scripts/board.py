"""A local contact sheet. Only verified relative filenames and shot names enter the page."""

import os
from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote

_MARKER = "<!doctype html>\n<!-- Flow Takes review -->"
_HEAD = """<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' file: data:; media-src 'self' file:; base-uri 'none'; form-action 'none'">
<link rel="icon" href="data:,">
<title>Review • Flow Takes</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f8f6ee;color:#132727;font:16px/1.45 system-ui,sans-serif}
main{margin:0 auto;max-width:1450px;padding:clamp(16px,4vw,60px)}
header{display:flex;align-items:center;gap:12px;border-bottom:1px solid #b5b9af;padding-bottom:18px}
b{letter-spacing:-.04em;font-size:21px}header b:before{content:"";display:inline-block;background:#ed542e;
width:22px;height:16px;border-radius:2px;transform:skew(-14deg);margin-right:10px;box-shadow:4px -4px #ffb335}
small,summary,code{font:600 12px/1.5 ui-monospace,monospace;letter-spacing:.04em}
header small{margin-left:auto}h1{font-size:clamp(35px,6vw,78px);letter-spacing:-.044em;margin:34px 0 0;line-height:1.1}
p{margin:10px 0 26px;color:#475653}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:22px}
h2{font-size:20px;margin:0;letter-spacing:-.03em;overflow-wrap:anywhere}
article{min-width:0;background:#fff;border:1px solid #d8d9ce;border-radius:15px;padding:15px;align-self:start}
section{padding-top:10px}img,video{display:block;width:100%;max-height:55vh;object-fit:contain;border-radius:7px;background:#e4e5dc}audio{width:100%}
figcaption{display:flex;align-items:center;justify-content:space-between;gap:8px;overflow-wrap:anywhere;font-size:14px;margin:8px 0}
figure{margin:4px 0 0}a{color:#124d58;text-underline-offset:3px}a:hover{color:#9e3010}small{color:#495c5b}
summary{cursor:pointer;padding:13px 0 3px;text-decoration:underline;text-underline-offset:4px}
details{border-top:1px solid #deded7;margin-top:14px}footer{margin:28px 0 0;color:#5e6961;font-size:13px}
</style><main><header><b>Flow Takes</b><small>LOCAL REVIEW</small></header>"""


def _tile(row):
    html = [f'<section><small>TAKE {row["rev"]:02d} &nbsp; / &nbsp; {escape(row["state"].upper())}</small>']
    for meta in row["files"]:
        url = escape(quote(meta["path"]), quote=True)
        filename = escape(Path(meta["path"]).name)
        if meta["mime"].startswith("video/"):
            media = f'<video controls playsinline preload="metadata" src="{url}"></video>'
        elif meta["mime"].startswith("audio/"):
            media = f'<audio controls preload="metadata" src="{url}"></audio>'
        else:
            media = f'<img alt="{filename}" src="{url}">'
        size = meta["size"]
        detail = "Hybrid SVG · " if meta.get("hybrid") else ""
        html.append(f'<figure>{media}<figcaption><a download href="{url}">{filename}</a>'
                    f'<small>{detail}{size:,} B</small></figcaption></figure>')
    if row.get("label"):
        html.append("<p>Uploaded · " + escape(row["label"]) + "</p>")
    return "".join(html) + "</section>"


def render(project):
    stats = project.verify()
    groups = {}
    rows = project.rows()
    for row in rows:
        groups.setdefault(row["name"], []).append(row)
    sample = bool(rows) and all(r["spec"]["via"] == "demo" for r in rows)
    heading = "Island mail" if sample else "Shot review"
    note = ("Illustrated sample · Compare the two versions of 02-flight. Only the middle shot changed."
            if sample else "Latest saved take first. Expand a shot to compare earlier versions.")
    shots = "shot" if len(groups) == 1 else "shots"
    files = "file" if stats["verified"] == 1 else "files"
    intro = (f'<h1>{heading}</h1><p>{len(groups)} {shots} · {stats["verified"]} '
             f'{files} checked<br>{note}</p><div class="grid">')
    fragments = [_MARKER, _HEAD, intro]
    for name, revisions in groups.items():
        fragments.append(f"<article><h2>{escape(name)}</h2>")
        saved = [r for r in revisions if r["state"] == "saved"]
        if revisions[-1]["state"] != "saved":
            fragments.append(_tile(revisions[-1]))
        if saved:
            fragments.append(_tile(saved[-1]))
        for prev in reversed(saved[:-1]):
            fragments.append(f'<details><summary>Compare with take {prev["rev"]:02d}</summary>'
                             + _tile(prev) + '</details>')
        fragments.append("</article>")
    footer = ("Island mail · Offline example from Flow Takes" if sample else
              "Local review · Run board again after changes.")
    fragments.append(f'</div><footer>{footer}</footer></main></html>')
    dest = project.root / "takes.html"
    if dest.is_symlink():
        raise ValueError("Unexpected link at takes.html")
    if dest.exists():
        with dest.open("rb") as old:
            if not old.read(72).startswith(_MARKER.encode()):
                raise ValueError("An unrelated takes.html already exists. It was left intact.")
    with NamedTemporaryFile(dir=project.root, delete=False) as stream:
        stream.write("\n".join(fragments).encode("utf-8"))
    try:
        os.replace(stream.name, dest)
    finally:
        Path(stream.name).unlink(missing_ok=True)
    return dest
