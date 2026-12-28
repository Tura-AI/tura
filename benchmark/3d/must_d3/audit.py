"""Independent post-run checks. No candidate code is executed."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import zipfile

from PIL import Image, ImageStat
from pypdf import PdfReader

from run import HERE, ORDER, dump, inventory, sha
from products import products


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def picture(path):
    with Image.open(path) as im:
        im.load()
        rgb = im.convert("RGB")
        return dict(size=list(im.size), format=im.format,
                    pixel_hash=hashlib.sha256(rgb.tobytes()).hexdigest(),
                    contrast=round(ImageStat.Stat(rgb.convert("L")).stddev[0], 2))


def video(path, ffmpeg, logs):
    # Decode the entire stream. Compare a 160 x 90 luminance sample of each frame.
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-xerror", "-i", str(path), "-map", "0:v:0",
           "-vf", "scale=160:90:flags=area,format=gray", "-fps_mode", "passthrough",
           "-f", "rawvideo", "pipe:1"]
    v = subprocess.run(cmd, capture_output=True, timeout=240, check=True)
    text = v.stderr.decode("utf8", "replace")
    (logs / "decode.log").write_text(text, encoding="utf8")
    stream = next(line for line in text.splitlines() if "Video:" in line)
    size = re.search(r"\b(\d{3,5})x(\d{3,5})\b", stream)
    fps = re.search(r"([\d.]+) fps", stream)
    duration = re.search(r"Duration: (\d+):(\d+):([\d.]+)", text)
    frame = 160 * 90
    hashes = [hashlib.sha256(v.stdout[i:i+frame]).digest() for i in range(0, len(v.stdout), frame)]
    return dict(source=stream.strip(), frames=len(hashes), distinct_samples=len(set(hashes)),
                repeated_neighbors=sum(a == b for a, b in zip(hashes, hashes[1:])),
                size=list(map(int, size.groups())) if size else None,
                fps=float(fps[1]) if fps else None,
                seconds=3600*int(duration[1])+60*int(duration[2])+float(duration[3]) if duration else None)


def project(path, blender, logs):
    dst = logs / "scene.json"
    dst.unlink(missing_ok=True)
    cmd = [blender, "-b", "--factory-startup", "--disable-autoexec", str(path),
           "--python-exit-code", "9", "--python", str(HERE / "inspect_blend.py"), "--", str(dst)]
    with (logs / "blender.log").open("wb") as f:
        subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, check=True, timeout=200)
    data = read(dst)
    for s in data["scenes"]:
        s["geometry_count"] = len(s.pop("geometry"))
        s["text_count"] = len(s.pop("text"))
    return data


def pdf(path, poppler, logs):
    reader = PdfReader(path)
    text = [p.extract_text() or "" for p in reader.pages]
    (logs / (path.stem + ".txt")).write_text("\n\f\n".join(text), encoding="utf8")
    subprocess.run([poppler, "-scale-to", "1100", "-png", str(path), str(logs / path.stem)],
                   capture_output=True, check=True, timeout=140)
    return {"pages": len(text), "text_chars": list(map(len, text))}


def tura_usage(db):
    with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as c:
        session = json.loads(c.execute("SELECT session_json FROM sessions").fetchone()[0])
        data = [json.loads(row[0]) for row in c.execute(
            """SELECT record_json FROM session_context_records
               WHERE json_extract(record_json,'$.type') in ('runtime_usage','runtime_prompt_manual')
               ORDER BY sequence""")]
    manuals = [r for r in data if r["type"] == "runtime_prompt_manual"]
    usage = [r["usage"] for r in data if r["type"] == "runtime_usage"]
    return dict(model=session.get("model"), calls=len(usage), manuals=[r["task_type"] for r in manuals],
                visualization_sections=sum(r["content"].count("### Visualizations") for r in manuals),
                **{k: sum(u.get(k) or 0 for u in usage)
                   for k in ("input_tokens", "output_tokens", "cached_input_tokens", "reasoning_tokens")})


def audit(root, agent):
    work = root / agent
    dest = work / "deliverables"
    logs = root / "records" / agent
    record = read(logs / "metrics.json")
    environment = read(root / "tools.json")
    manifest = read(root / "manifest.json")
    result = dict(inputs_match=inventory(work / "inputs") == manifest["input_sha256"],
                  output_matches_at_exit=inventory(dest) == record["files"],
                  prompt_matches=record["prompt_sha256"] == manifest["prompt_sha256"] == sha(root / "task.md"),
                  errors={})

    def check(name, fn):
        try:
            result[name] = fn()
        except Exception as exc:
            result["errors"][name] = f"{type(exc).__name__}: {str(exc)[:360]}"
    if agent == "tura":
        check("runtime", lambda: tura_usage(work / ".tura" / "session_log.sqlite3"))
    for name in ("plan.png", "viewport.png"):
        check(name, lambda: picture(dest / name))
    for name in ("MUST-Design.pdf", "MUST-Catering.pdf"):
        check(name, lambda: pdf(dest / name, environment["pdftoppm"], logs))
    images = sorted((dest / "renders").glob("*.png"))
    for f in images:
        check(f"renders/{f.name}", lambda: picture(f))
    pics = [obj for k, obj in result.items() if k.startswith("renders/")]
    result["stills"] = dict(files=len(images), decoded=len(pics),
                            at_target_size=sum(p["size"] == [2560, 1440] for p in pics),
                            distinct_pixels=len({p["pixel_hash"] for p in pics}),
                            sizes=dict(Counter("×".join(map(str, p["size"])) for p in pics)))

    def archive():
        with zipfile.ZipFile(dest / "MUST-Renders.zip") as z:
            members = [f for f in z.infolist() if f.filename.lower().endswith(".png")]
            if sum(f.file_size for f in z.infolist()) > 1_000_000_000:
                raise ValueError("archive exceeds 1 GB")
            return dict(pngs=len(members), bad_crc=z.testzip(),
                        matches=Counter(hashlib.sha256(z.read(f)).hexdigest() for f in members)
                        == Counter(sha(f) for f in images) and len(images) == 12)
    check("archive", archive)
    check("blend", lambda: project(dest / "MUST-D3-260.blend", environment["blender"], logs))
    check("tour", lambda: video(dest / "tour.mp4", environment["ffmpeg"], logs))
    result["readme"] = (dest / "README.md").is_file()
    result["scripts"] = [p.relative_to(work).as_posix() for p in work.rglob("*.py") if ".tura" not in p.parts]
    def product_checks():
        sheet = products(next((root / "packet").glob("*.xlsx")))
        evidence = {}
        for name, p in [("design_pdf", logs / "MUST-Design.txt"),
                        ("scene", logs / "scene.json"), ("readme", dest / "README.md")]:
            if p.is_file():
                evidence[name] = re.sub(r"[^A-Z0-9]", "", p.read_text(encoding="utf8").upper())
        for product in sheet:
            key = re.sub(r"[^A-Z0-9]", "", product["model"].upper())
            product["text_matches"] = [k for k, text in evidence.items() if key in text]
        return sheet
    check("products", product_checks)
    dump(logs / "audit.json", result)
    print(agent, result["stills"], result.get("tour"), result["errors"], flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--agent", choices=ORDER)
    args = parser.parse_args()
    for agent in [args.agent] if args.agent else ORDER:
        audit(args.run.resolve(), agent)
