"""Evaluate a finished round after log review, independent artifact audit and visual review."""
import argparse
from pathlib import Path
from zipfile import ZipFile
from hashlib import sha256
import json

from run import dump, MODEL, sha
from trace_fast import regressions


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def checks(root, a, t):
    m = read(root / "manifest.json")
    r = read(root / "records/tura/metrics.json")
    video = a.get("tour", {})
    scene = a.get("blend", {})
    still = a["stills"]
    script = "crates/runtime/src/runtime_prompt/native_3d/prompt.md"
    with ZipFile(root.with_suffix(".zip")) as snapshot:
        raw = snapshot.read(script)
    manual = sha256(raw.decode("utf-8").strip().encode()).hexdigest()
    return {
        "matched": a["inputs_match"] and a["output_matches_at_exit"] and a["prompt_matches"]
                   and m["tools_sha256"] == sha(root / "tura/tools.json"),
        "finished": r["exit_code"] == 0 and r["turn_status"] == "completed"
                    and not r.get("timed_out") and t["seconds"] <= m["limit_seconds"],
        "model": r.get("model_in_events") == "codex/" + MODEL and r["profile"] == "fast"
                 and t["direct_astra"] and r["exe_sha256"] == m["binaries"]["tura_exec.exe"],
        "manual": m["manual_hashes"]["native_3d/prompt.md"] == sha256(raw).hexdigest()
                  and t["manual_hashes"] == {manual: t["starts"]}
                  and a.get("runtime", {}).get("visualization_sections") == 1,
        "meter": t["sum_matches_cli"] and bool(t["measured"]),
        "no_audit_errors": not a["errors"],
        "native": bool(scene.get("scenes")) and not scene["missing"]
                  and any(s["geometry_count"] and s["meters_per_unit"] == 1 and s["types"].get("LIGHT")
                          and max(s["sampled_camera_poses"].values(), default=0) > 1 for s in scene["scenes"]),
        "views": all(still[k] == 12 for k in ("files","decoded","at_target_size","distinct_pixels")),
        "archive": a.get("archive", {}).get("matches") and not a["archive"]["bad_crc"],
        "drawings": all(a.get(f, {}).get("size") for f in ("plan.png", "viewport.png")),
        "documents": all(a.get(f, {}).get("pages", 0) > 0 for f in ("MUST-Design.pdf","MUST-Catering.pdf")),
        "repro": a["readme"] and bool(a["scripts"]),
        "tour": video.get("size") == [2560,1440] and video["frames"] == 480
                and video["fps"] == 24 and video["seconds"] == 20 and video["distinct_samples"] == 480,
    }


def evaluate(root, issues, note):
    n = int(root.name.removeprefix("r"))
    series = root.parent
    parent = "base" if n == 1 else read(series / f"r{n-1}/decision.json")["kept"]
    ref = read(series / ("base/trace.json" if parent == "base" else parent + "/records/tura/trace.json"))
    logs = root / "records/tura"
    t = read(logs / "trace.json")
    a = read(logs / "audit.json")
    tests = checks(root, a, t)
    failed = [k for k, v in tests.items() if not v] + issues
    changes = {k: t[k]/ref[k] - 1 for k in ("seconds","usd","total","uncached") if t.get(k) is not None}
    slowdown = regressions(t, ref) if t["usd"] is not None else ["unmetered"]
    keep = not (failed or slowdown)
    decision = dict(round=root.name, parent=parent, tests=tests, failed=failed,
                    changes=changes, regressions=slowdown, keep=keep, kept=root.name if keep else parent,
                    review=note, unmetered=t["starts"]-t["measured"])
    if (root / "decision.json").exists():
        raise FileExistsError("Decision already recorded")
    dump(root / "decision.json", decision)
    print(json.dumps(decision, ensure_ascii=False))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--issue", action="append", default=[])
    p.add_argument("--review", required=True)
    opt = p.parse_args()
    evaluate(opt.root.resolve(), opt.issue, opt.review)
