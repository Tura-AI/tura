"""Run one fresh Fast candidate. Review the resulting trace before starting the next one."""
import argparse
import json
import os
from pathlib import Path

import run


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--reference", type=Path, required=True)
    p.add_argument("--source", type=Path, default=run.DOCS / "3d task")
    p.add_argument("--tura", default="tura_exec")
    args = p.parse_args()
    root = args.root.resolve()
    previous = json.loads((args.reference / "manifest.json").read_text(encoding="utf8"))
    exe = run.executable(args.tura)
    m = run.prepare(args, root)
    for key in ("input_sha256", "prompt_sha256", "model", "effort", "limit_seconds"):
        if m[key] != previous[key]:
            raise ValueError(f"Reference mismatch: {key}")
    manuals = "native_3d,editorial"
    source = run.REPO / "crates/runtime/src/runtime_prompt"
    os.environ["TURA_RUNTIME_PROMPT_ROOT"] = str(source)
    m.update(order=["tura"], profile="fast", initial_task_types=manuals,
             manual_hashes=run.inventory(source),
             binaries={p.name: run.sha(p) for p in Path(exe).parent.glob("tura*.exe")})
    run.dump(root / "manifest.json", m)
    run.run(root, "tura", m, exe, None, profile="fast", manuals=manuals)


if __name__ == "__main__":
    main()
