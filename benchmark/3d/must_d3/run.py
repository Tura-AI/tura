"""Run one matched, fresh-workspace exhibition-design task, Tura before Codex."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
DOCS = REPO.parent
MODEL = "gpt-6.3-astra"
ORDER = ("tura", "codex")
LIMIT = 3600
PROMPT = (HERE / "task.md").read_text(encoding="utf-8").strip().encode("utf-8")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inventory(root):
    return {p.relative_to(root).as_posix(): sha(p)
            for p in sorted(root.rglob("*")) if p.is_file() and not p.is_symlink()}


def asset_files(source, target):
    target.mkdir()
    with zipfile.ZipFile(source / "MUST3月意大利展.zip", metadata_encoding="utf-8") as archive:
        for info in archive.infolist():
            name = PurePosixPath(info.filename)
            if info.is_dir() or "__MACOSX" in name.parts or name.name.startswith("."):
                continue
            if name.suffix.lower() not in {".xlsx", ".pdf", ".txt"}:
                continue
            if any(c in name.name for c in "\\:") or info.file_size > 100_000_000:
                raise ValueError(name)
            with archive.open(info) as src, (target / name.name).open("xb") as dst:
                shutil.copyfileobj(src, dst)
    suffixes = sorted(p.suffix.lower() for p in target.iterdir())
    if suffixes != [".pdf", ".pdf", ".pdf", ".txt", ".xlsx"]:
        raise ValueError(f"Unexpected source packet: {suffixes}")


def executable(name):
    path = shutil.which(name)
    if not path:
        raise FileNotFoundError(name)
    return str(Path(path).absolute())


def prepare(args, root):
    tools = {"python": sys.executable, **{k: executable(k) for k in ("blender", "ffmpeg", "pdftoppm")}}
    root.mkdir(parents=True, exist_ok=False)
    asset_files(args.source, root / "packet")
    dump(root / "tools.json", tools)
    (root / "task.md").write_bytes(PROMPT)
    manifest = {"input_sha256": inventory(root / "packet"), "prompt_sha256": sha(root / "task.md"),
                "tools_sha256": sha(root / "tools.json"), "model": MODEL, "effort": "high",
                "order": list(ORDER), "limit_seconds": LIMIT, "created_utc": now(),
                "git_head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip(),
                "codex_version": subprocess.check_output([executable("codex"), "--version"], text=True).strip()}
    dump(root / "manifest.json", manifest)
    return manifest


def accounting(log):
    events, usage, errors, declared, status, count = 0, [], 0, None, None, 0
    with log.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict):
                continue
            events += 1
            kind = e.get("type")
            declared = e.get("model") or declared
            if kind in ("turn.failed", "error"):
                errors += 1
            if kind == "item.completed" and (e.get("item") or {}).get("type") == "command_execution":
                count += 1
            if kind == "turn.completed":
                status = e.get("status", "completed")
                if isinstance(e.get("usage"), dict):
                    usage.append(e["usage"])
    result = dict(events=events, error_events=errors, model_in_events=declared,
                  turn_status=status, command_events=count, raw_usage=usage)
    if usage and all(isinstance(t.get(k), int) for k in ("input_tokens", "output_tokens") for t in usage):
        i, o = [sum(t[k] for t in usage) for k in ("input_tokens", "output_tokens")]
        if i + o > 0:
            result.update(input_tokens=i, output_tokens=o, total=i + o)
            if all(isinstance(t.get("cached_input_tokens"), int) for t in usage):
                cached = sum(t["cached_input_tokens"] for t in usage)
                result.update(cached=cached, uncached_plus_output=i - cached + o)
    return result


def command(agent, cwd, logs, env, tura, sandbox, *, profile="balanced", manuals=None):
    base = ["-C", str(cwd), "--json", "--output-last-message", str(logs / "answer.md")]
    if agent == "tura":
        env.update(TURA_PROJECT_ROOT=str(REPO), TURA_SESSION_ACCELERATION_ENABLED="0",
                   TURA_HOME=str(logs / "tura-home"), TURA_EXEC_TIMEOUT_SECS=str(LIMIT + 10))
        env["PATH"] = str(Path(tura).parent) + os.pathsep + env["PATH"]
        if manuals:
            env["TURA_INITIAL_TASK_TYPES"] = manuals
        else:
            env.pop("TURA_INITIAL_TASK_TYPES", None)
        return [tura, "--agent", profile, "--model", "codex/" + MODEL,
                "--reasoning-effort", "high", "--shll", *base]
    return [executable("codex"), "exec", "--ephemeral", "--ignore-user-config", "--no-subagents",
            "--skip-git-repo-check", "-s", sandbox, "-c", 'approval_policy="never"',
            "-m", MODEL, "-c", 'model_reasoning_effort="high"',
            *base, "-"]


def run(root, agent, manifest, tura, sandbox, *, profile="balanced", manuals=None):
    cwd = root / agent
    logs = root / "records" / agent
    cwd.mkdir()
    logs.mkdir(parents=True)
    shutil.copytree(root / "packet", cwd / "inputs")
    shutil.copyfile(root / "tools.json", cwd / "tools.json")
    if (inventory(cwd / "inputs") != manifest["input_sha256"] or
            sha(cwd / "tools.json") != manifest["tools_sha256"] or
            hashlib.sha256(PROMPT).hexdigest() != manifest["prompt_sha256"]):
        raise ValueError("Benchmark input changed")
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    env["PATH"] = os.pathsep.join([str(Path(v).parent)
                                  for v in json.loads((cwd/"tools.json").read_text(encoding="utf8")).values()]
                                 + [env["PATH"]])
    cmd = command(agent, cwd, logs, env, tura, sandbox, profile=profile, manuals=manuals)
    meta = {"agent": agent, "model": MODEL, "command": cmd, "exe_sha256": sha(Path(cmd[0])),
            "started_utc": now(), "prompt_sha256": manifest["prompt_sha256"]}
    if agent == "tura":
        meta.update(profile=profile, initial_task_types=manuals)
    log = logs / "events.jsonl"
    print(agent, meta["started_utc"], flush=True)
    with log.open("xb") as out, (logs / "stderr.log").open("xb") as err:
        start = time.monotonic()
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=out, stderr=err, cwd=cwd, env=env)
        meta["pid"] = proc.pid
        dump(logs / "started.json", meta)
        try:
            proc.communicate(input=PROMPT, timeout=LIMIT)
        except subprocess.TimeoutExpired:
            meta["timed_out"] = True
            if os.name == "nt":
                subprocess.run(["taskkill.exe", "/T", "/F", "/PID", str(proc.pid)], check=False)
            else:
                proc.kill()
            proc.wait()
        meta.update(elapsed_seconds=round(time.monotonic() - start, 3),
                    ended_utc=now(), exit_code=proc.returncode)
    meta.update(accounting(log))
    meta["inputs_unchanged"] = inventory(cwd / "inputs") == manifest["input_sha256"]
    meta["files"] = inventory(cwd / "deliverables")
    dump(logs / "metrics.json", meta)
    print(agent, meta["exit_code"], meta["elapsed_seconds"], meta.get("total"), len(meta["files"]), flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", type=Path, default=DOCS / "3d task")
    ap.add_argument("--out", type=Path, default=DOCS / "tura-3d-benchmark" / time.strftime("%Y%m%d-%H%M%S"))
    ap.add_argument("--tura", default="tura_exec")
    ap.add_argument("--codex-sandbox", choices=("workspace-write", "danger-full-access"),
                    default="workspace-write", help="Choose the Codex execution environment")
    ap.add_argument("--prepare-only", action="store_true")
    ap.add_argument("--resume", action="store_true", help="Only start missing runs, never overwrite a workspace")
    args = ap.parse_args()
    root = args.out.resolve()
    print(root, flush=True)
    manifest = (json.loads((root / "manifest.json").read_text(encoding="utf8"))
                if args.resume else prepare(args, root))
    if args.prepare_only:
        return
    for agent in ORDER:
        if args.resume and (root / "records" / agent / "metrics.json").is_file():
            continue
        run(root, agent, manifest, executable(args.tura) if agent == "tura" else None, args.codex_sandbox)


if __name__ == "__main__":
    main()
