"""Verify public downloads on clean, disposable GitHub-hosted desktop runners."""
import hashlib
import json
import os
import platform
import plistlib
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

from tauri_gui_lifecycle_e2e import records, stop_process

WIN = sys.platform == "win32"
ROOT = Path(os.environ["RUNNER_TEMP"]) / "tura038"
LOG = ROOT / "logs"
BIN = ROOT / "target" / "release"
EXT = ".exe" if WIN else ""
TAG = "v0.1.38"
URL = f"https://github.com/Tura-AI/tura/releases/download/{TAG}/"
EXPECTED = {
    "tura-v0.1.38-windows-x64.zip": "372734d6a99b82a368706a224d626a9ddfc917ad75169585fe34d07f94fdbb4b",
    "tura-gui-only-v0.1.38-windows-x64-setup.exe": "9e414026c17ff6275a867c803e4a4a0b7caceab0c7cdc080b057820fdb91e6e0",
    "tura-v0.1.38-macos-arm64.tar.gz": "c00dc68cdfeabd2f1c96105e18c8c2d987bda4f513f756335448f51ba00f7600",
    "tura-gui-only-v0.1.38-macos-arm64.dmg": "c9446549bcf994416ac4cc699237b7f2e440e723219249437dd503563182b3a4",
}


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def report(message):
    print(message)
    with (LOG / "report.txt").open("a", encoding="utf-8") as out:
        print(message, file=out)


def download(name):
    dest = ROOT / name
    subprocess.run(["curl.exe" if WIN else "curl", "-fsSL", "--proto", "=https",
                    "--proto-redir", "=https", "--retry", "3", "--max-time", "180",
                    "-o", dest, URL + name], check=True)
    return dest


def install():
    arch = platform.machine().lower()
    report(f"OS {platform.platform()} host architecture {arch}")
    check((WIN and arch in ("amd64", "x86_64")) or
          (sys.platform == "darwin" and arch == "arm64"), "Wrong target CPU or OS")
    target = "windows-x64" if WIN else "macos-arm64"
    manifest = download("SHA256SUMS.txt").read_text().splitlines()
    files = []
    for name, digest in EXPECTED.items():
        if target not in name:
            continue
        file = download(name)
        with file.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        check(digest == actual and f"{actual}  {name}" in manifest, f"Bad digest for {name}")
        report(f"Verified {name} SHA256 {actual}")
        files.append(file)
    archive, setup = files
    if WIN:
        with zipfile.ZipFile(archive) as src:
            src.extractall(ROOT)
        subprocess.run([setup, "/S"], timeout=180, check=True)
        candidates = [Path(os.environ["LOCALAPPDATA"]) / "tura_gui" / "tura_gui.exe",
                      Path(os.environ["ProgramFiles"]) / "tura_gui" / "tura_gui.exe"]
        gui = next((p for p in candidates if p.is_file()), None)
        check(gui, f"Installer did not create tura_gui.exe in {candidates}")
        ps = ("$f=Get-Item -LiteralPath $env:CHECK_GUI; $f.VersionInfo.ProductVersion; "
              "(Get-AuthenticodeSignature -LiteralPath $env:CHECK_INSTALLER).Status.ToString()")
        details = subprocess.check_output(["pwsh", "-NoProfile", "-Command", ps],
                          env=dict(os.environ, CHECK_GUI=str(gui), CHECK_INSTALLER=str(setup)), text=True)
        report("Installed GUI version and setup signature: " + " / ".join(details.splitlines()))
        check(details.startswith("0.1.38"), "Unexpected GUI version")
    else:
        subprocess.run(["tar", "-xzf", archive, "-C", ROOT], check=True)
        mount = ROOT / "disk"
        mount.mkdir()
        subprocess.run(["hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mount, setup],
                       check=True, timeout=100)
        try:
            source, = list(mount.glob("*.app"))
            app = Path.home() / "Applications" / source.name
            app.parent.mkdir(exist_ok=True)
            subprocess.run(["ditto", source, app], check=True)
        finally:
            subprocess.run(["hdiutil", "detach", mount], check=True, timeout=60)
        info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
        check(info["CFBundleShortVersionString"] == "0.1.38", "Unexpected GUI version")
        gui = app / "Contents/MacOS" / info["CFBundleExecutable"]
        report(f"Installed {app.name} {info['CFBundleShortVersionString']}")
        for binary in [gui, BIN / "tura", BIN / "tura_gui", BIN / "tura_gateway"]:
            cpus = subprocess.check_output(["lipo", "-archs", binary], text=True).strip()
            check("arm64" in cpus.split(), f"Missing arm64 in {binary}")
            report(f"{binary.name} architecture {cpus}")
        for cmd in [["codesign", "-dv", "--verbose=2", app],
                    ["spctl", "--assess", "--type", "execute", "--verbose", app]]:
            sig = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
            report(f"{cmd[0]} status {sig.returncode}: {sig.stderr[:600]}")
    check(gui.is_file() and BIN not in gui.parents, "Expected independent installed client")
    report(f"Installed GUI path {gui}")
    (ROOT / "gui-path").write_text(str(gui), encoding="utf-8")
    for path in ["tura", "tura_gui", "tura_gateway", "tura_exec", "tura_router", "tura_runtime",
                 "tura_session_db"]:
        check((BIN / (path + EXT)).is_file(), f"Missing {path}")
    for path in ["config/provider_config.json", "tura_gui_dist/index.html",
                 "crates/runtime/src/runtime_prompt/native_3d/prompt.md"]:
        check((BIN / path).stat().st_size > 0, f"Missing {path}")
    report("Independent native GUI installed. Archive includes GUI, CLI, gateway and 3D manual.")


def get(url, path):
    with urllib.request.urlopen(url + path, timeout=6) as r:
        return json.load(r)


def check_startup(url, label):
    # The native client connects before its workspace and settings finish
    # loading. Measure this period separately from steady-state CLI traffic.
    latencies = []
    pids = set()
    for _ in range(6):
        start = time.monotonic()
        health = get(url, "/global/health")
        latencies.append(round(1000 * (time.monotonic() - start)))
        check(health["healthy"] is True, f"{label} unhealthy during startup")
        pids.add(health.get("pid"))
        time.sleep(1)
    report(f"{label} gateway PIDs {pids}, startup health latency (ms) {latencies}")
    check(len(pids) == 1, f"{label} gateway process changed during startup")
    return pids.pop()


def wait_event(trace, process, event, seconds=45):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        seen = records(trace)
        for row in seen:
            if row["pid"] == process.pid and row["event"] == event:
                return row["details"]
        if process.poll() is not None:
            raise RuntimeError(f"GUI exited {process.returncode} waiting for {event}. {seen[-8:]}")
        time.sleep(0.25)
    raise RuntimeError(f"No {event}. Trace {seen[-8:]}")


def verify():
    env = {k: v for k, v in os.environ.items() if not k.startswith("TURA_") and k != "PORT"}
    cli = BIN / ("tura" + EXT)
    installed = Path((ROOT / "gui-path").read_text(encoding="utf-8"))
    full = BIN / ("tura_gui" + EXT)
    help_text = subprocess.check_output([cli, "--help"], cwd=BIN, env=env, timeout=30)
    check(b"Usage" in help_text, "CLI help failed")
    report("CLI --help OK")
    endpoint = None
    probes = 0
    for cycle in range(1, 4):
        for kind, exe in [("archive", full), ("installer", installed)]:
            label = f"{kind}-{cycle}"
            trace = LOG / (label + ".jsonl")
            child_env = dict(env, TURA_GUI_LIFECYCLE_TRACE=str(trace))
            args = [exe]
            if kind == "installer":
                args += ["--gateway-url", endpoint]
            start = time.monotonic()
            with (LOG / (label + ".log")).open("wb") as log:
                proc = subprocess.Popen(args, cwd=exe.parent, env=child_env,
                                        stdin=subprocess.DEVNULL, stdout=log, stderr=log)
                try:
                    wait_event(trace, proc, "primary_setup")
                    details = wait_event(trace, proc, "gateway_connected", seconds=60)
                    check(details["status"] == "connected", str(details))
                    active = details["gateway_url"].rstrip("/")
                    check(active.startswith("http://127.0.0.1:"), f"Unexpected gateway {active}")
                    if endpoint is None:
                        endpoint = active
                        check(active == "http://127.0.0.1:4126", "Unexpected default port")
                    check(active == endpoint, "GUI selected a different gateway")
                    report(f"{label} connected to {active} in {time.monotonic()-start:.2f}s")
                    if cycle == 1:
                        again = subprocess.run([exe, "--gateway-url", active, "--workspace", str(ROOT)],
                            cwd=exe.parent, env=child_env, timeout=25, stdout=log, stderr=log)
                        check(again.returncode == 0, "Second launch failed")
                        wait_event(trace, proc, "second_instance_received")
                        wait_event(trace, proc, "window_restored")
                        report(f"{label} second launch returned to the original process")
                    pid = check_startup(active, label)
                    for group in ["agent", "persona", "provider"]:
                        result = subprocess.run(
                            [cli, "--gateway-url", active, group, "list", "--json"],
                            cwd=BIN, env=env, timeout=30, capture_output=True)
                        if result.returncode:
                            report(f"{label} {group} exit {result.returncode}: {result.stderr[:500]}")
                            check_startup(active, label + "-after-error")
                            raise RuntimeError(f"{label} {group} CLI operation failed")
                        data = json.loads(result.stdout)
                        check(len(data["all"]) > 0 if group == "provider" else len(data) == 3,
                              f"Unexpected {group} catalog")
                    for _ in range(30):
                        check(proc.poll() is None, "GUI process exited")
                        health = get(active, "/global/health")
                        check(health["healthy"] is True and health.get("pid") == pid,
                              "Gateway health or PID changed")
                        tools = get(active, "/tool")
                        check(len(tools) == 9 and all(t["enabled"] and t.get("state") != "Unavailable"
                              for t in tools), "Tool registry failed")
                        probes += 1
                        time.sleep(1)
                    check(proc.poll() is None, "GUI process exited at end of cycle")
                    events = records(trace)
                    results = [e["event"] for e in events
                               if e["event"] in ("gateway_connected", "gateway_error")]
                    check(results[-1] == "gateway_connected", f"Gateway error in {label}")
                    report(f"{label} startup events {results}")
                    report(f"{label} passed agent, persona, provider and 30 health/tool checks")
                finally:
                    stop_process(proc)
            time.sleep(2)
    report(f"PASS: 3 launches per GUI, 2 single-instance checks, {probes} health + {probes} tool checks.")


if __name__ == "__main__":
    check(os.getenv("GITHUB_ACTIONS") == "true", "Run on disposable CI hosts only")
    LOG.mkdir(exist_ok=True, parents=True)
    {"install": install, "run": verify}[sys.argv[1]]()
