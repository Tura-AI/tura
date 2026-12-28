"""Run cargo audit with the verified zbus 5.x backport until RustSec catches up."""

from datetime import date, datetime, timezone
from pathlib import Path
import subprocess
import tomllib


def audit_args(lock, today):
    # Tauri's single-instance plugin requires zbus 5. The 5.19.1 release
    # backported the fix that RustSec initially listed for 6.9.0 only.
    # https://github.com/z-galaxy/zbus/releases/tag/zbus-5.19.1
    # Remove this workaround after https://github.com/RustSec/advisory-db/pull/3841
    zbus = [p for p in lock["package"] if p["name"] == "zbus"]
    if (today < date(2027, 1, 15) and len(zbus) == 1
            and zbus[0]["version"] == "5.19.1"
            and zbus[0].get("source") == "registry+https://github.com/rust-lang/crates.io-index"
            and zbus[0].get("checksum") == "2da099b19fd41254aef284ef9072100ec53f8f456bad64bd819155c333253b0b"):
        return ["--ignore", "RUSTSEC-2026-0724"]
    return []


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    with (root / "Cargo.lock").open("rb") as f:
        args = audit_args(tomllib.load(f), datetime.now(timezone.utc).date())
    if args:
        print("RUSTSEC-2026-0724 fixed in zbus 5.19.1 (RustSec/advisory-db#3841)", flush=True)
    raise SystemExit(subprocess.call(["cargo", "audit", *args], cwd=root))
