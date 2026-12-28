"""Save an immutable copy of benchmark sources or apply an audited round decision."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

from run import HERE, REPO, dump

VERSIONS = ["base"] + [f"r{i}" for i in range(1, 6)]


def snapshot(series, version, repo=REPO):
    series.mkdir(parents=True, exist_ok=True)
    names = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--",
         "agents", "crates", HERE.relative_to(REPO).as_posix(), "docs/core", "docs/start"],
        text=True, encoding="utf8", cwd=repo)
    with zipfile.ZipFile(series / (version + ".zip"), "x", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=3) as z:
        for path in sorted(set(names.split("\0")) - {""}):
            if (repo / path).is_file() and not (repo / path).is_symlink():
                z.write(repo / path, path)


def select(series, cur, repo=REPO):
    if cur not in VERSIONS[1:]:
        raise ValueError(cur)
    result = series / cur
    d = json.loads((result / "decision.json").read_text(encoding="utf8"))
    parent = d["parent"]
    if parent not in VERSIONS[:VERSIONS.index(cur)] or d["round"] != cur:
        raise ValueError(parent)
    if d["kept"] != (cur if d["keep"] else parent):
        raise ValueError("Decision and selected version disagree")
    changes, delta = [], []
    with zipfile.ZipFile(series / (cur + ".zip")) as new, zipfile.ZipFile(series / (parent + ".zip")) as old:
        for path in sorted(set(new.namelist()) | set(old.namelist())):
            if not path.startswith(("crates/", "agents/")):
                continue
            a = old.read(path) if path in old.NameToInfo else None
            b = new.read(path) if path in new.NameToInfo else None
            if a == b:
                continue
            p = (repo / path).resolve()
            if not (p.is_relative_to((repo / "crates").resolve()) or
                    p.is_relative_to((repo / "agents").resolve())) or p.suffix not in {".rs", ".toml", ".json", ".md"}:
                raise ValueError(p)
            if (p.read_bytes() if p.is_file() else None) != b:
                raise RuntimeError("Concurrent edit at " + path)
            changes.append((path, p, a, b))
            delta.extend(difflib.unified_diff((a or b"").decode("utf8").splitlines(True),
                         (b or b"").decode("utf8").splitlines(True), fromfile="a/" + path if a is not None else "/dev/null",
                         tofile="b/" + path if b is not None else "/dev/null"))
    if not changes:
        raise RuntimeError("Empty candidate")
    (result / "candidate.diff").write_bytes("".join(delta).encode("utf8"))
    proofs = {}
    for path, p, a, b in changes:
        if not d["keep"]:
            if a is None:
                p.unlink()
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(a)
        expected = b if d["keep"] else a
        actual = p.read_bytes() if p.is_file() else None
        if expected != actual:
            raise RuntimeError("Not restored " + path)
        proofs[path] = hashlib.sha256(actual).hexdigest() if actual is not None else None
    out = dict(candidate=cur, restored=not d["keep"], active=d["kept"], files=proofs)
    dump(result / "state.json", out)
    print(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("snapshot", "select"))
    parser.add_argument("series", type=Path)
    parser.add_argument("version", choices=VERSIONS)
    args = parser.parse_args()
    (snapshot if args.action == "snapshot" else select)(args.series.resolve(), args.version)
