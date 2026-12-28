"""Read only the captured Tura inputs/usage, never replay a request. Write aggregate evidence."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from run import dump


def cost(i, c, o):
    """Equivalent USD at Standard Codex rates. Cached tokens are included in i."""
    if not (0 <= c <= i and 0 <= o):
        raise ValueError((i, c, o))
    return (80 * (i - c) + 4 * c + 400 * o) / 10_000_000


def regressions(current, previous):
    # Decimal thresholds apply to unrounded values. Quality is a separate hard gate.
    from decimal import Decimal
    return [k for k in ("seconds", "usd") if
            Decimal(str(current[k])) > Decimal("1.05") * Decimal(str(previous[k]))]


def prefix(prev, cur):
    a, b = prev["messages"], cur["messages"]
    return next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))


def details(c):
    usage, batches, manuals = {}, {}, {}
    for raw, in c.execute("""select record_json from session_context_records
         where json_extract(record_json,'$.type') in ('runtime_usage','tool_result','runtime_prompt_manual')
         order by sequence"""):
        r = json.loads(raw)
        if r["type"] == "runtime_prompt_manual":
            manuals.setdefault(r["task_type"], []).append(r["content"])
        elif r["type"] == "runtime_usage":
            usage[r["runtime_id"]] = r["usage"]
        else:
            batches.setdefault(r["runtime_id"], []).append(r)
    return usage, batches, manuals


def commands(batches):
    kinds = []
    failures = 0
    for batch in batches:
        results = (batch.get("output") or {}).get("results", [])
        for item in results:
            output = item.get("output")
            if not item.get("success") or isinstance(output, dict) and output.get("exit_code") not in (0, None):
                failures += 1
        for cmd in batch["input"].get("commands", []):
            kind = cmd.get("command_type", "?")
            line = cmd.get("command_line", "")
            if kind == "shell_command":
                if re.search(r"(?i)^(Get-Date|Get-Process|Get-ChildItem|Get-Content .*?-Tail|Select-String TIMING)", line):
                    kind = "status_or_list"
                else:
                    kind = "shell"
            kinds.append((cmd.get("step", 1), kind))
    return kinds, failures


def export(root, output=None):
    logs = root / "records/tura"
    target = output or logs
    target.mkdir(parents=True, exist_ok=True)
    db = root / "tura/.tura/session_log.sqlite3"
    c = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
    c.execute("BEGIN")
    usage, batches, manuals = details(c)
    prev, rows = None, []
    for rid, raw in c.execute("""select runtime_id,event_json from runtime_events
            where json_extract(event_json,'$.event')='input_captured' order by rowid"""):
        req = json.loads(raw)["input"]
        events = {e["event"]: e for x, in c.execute(
            "select event_json from runtime_events where runtime_id=? order by event_seq", (rid,))
                  if (e := json.loads(x))}
        if "call_started" not in events:
            continue
        u = usage.get(rid, {})
        inp, cached, out = [u.get(k) for k in ("input_tokens", "cached_input_tokens", "output_tokens")]
        if u:
            final = events["runtime_finished"]["usage"]
            for key in ("input_tokens", "cached_input_tokens", "output_tokens"):
                if u[key] != final[key]:
                    raise ValueError((rid, key))
        msgs = req["messages"]
        common = prefix(prev, req) if prev else 0
        nprev = len(prev["messages"]) if prev else 0
        cmds, failures = commands(batches.get(rid, []))
        opts = req.get("options") or {}
        status = "metered" if u else "missing"
        if not u:
            early = (events.get("output_captured", {}).get("output") or {}).get("streamed_command_run_result") or {}
            status = early.get("early_finish_reason") or ("failed" if "runtime_failed" in events else "no_usage")
        manual = [m["content"] for m in msgs if m.get("role") == "system"
                  and str(m.get("content")).startswith("## Native 3D Operation Manual")]
        ident = str(msgs[0].get("content", ""))
        rows.append(dict(call=len(rows)+1, start=events["call_started"]["called_at"], status=status,
                         input=inp, cached=cached, uncached=inp-cached if u else None, output=out,
                         hit=cached/inp if inp else None, reasoning=u.get("reasoning_tokens"),
                         ttft_ms=u.get("time_to_first_token_ms"), latency_ms=u.get("latency_ms"),
                         messages=len(msgs), previous=nprev, prefix=common,
                         append_only=common == nprev if prev else None,
                         tools_equal=prev["tools"] == req["tools"] if prev else None,
                         options_equal=prev["options"] == opts if prev else None,
                         key_equal=prev["options"].get("prompt_cache_key") == opts.get("prompt_cache_key") if prev else None,
                         has_key=bool(opts.get("prompt_cache_key")), native_count=len(manual),
                         native_sha256=hashlib.sha256(manual[0].encode()).hexdigest() if manual else None,
                         direct_astra=("You are direct," in ident and "gpt-6.3-astra" in ident
                                       and opts.get("reasoning_effort") == "high" and not opts.get("service_tier")),
                         snapshots=sum(m.get("role") == "developer" and str(m.get("content")).startswith("<WORKSPACE_SNAPSHOT>") for m in msgs),
                         commands=len(cmds), steps=len(set(s for s, _ in cmds)), failures=failures,
                         status_or_list=sum(k == "status_or_list" for _, k in cmds),
                         chain=" ".join(f"{s}/{k}" for s, k in cmds)))
        prev = req
    actual = c.execute("""select count(*) from runtime_events where
                       json_extract(event_json,'$.event')='call_started'""").fetchone()[0]
    c.close()
    if len(rows) != actual or len(usage) != sum(r["status"] == "metered" for r in rows):
        raise ValueError("Incomplete trace")
    with (target / "calls.csv").open("w", encoding="utf-8-sig", newline="") as f:
        if rows:
            w = csv.DictWriter(f, fieldnames=rows[0])
            w.writeheader()
            w.writerows(rows)
    def total(key):
        return sum(r[key] or 0 for r in rows)
    i, h, o = total("input"), total("cached"), total("output")
    meta = json.loads((logs / "metrics.json").read_text(encoding="utf8"))
    native = Counter(r["native_sha256"] for r in rows if r["native_sha256"])
    res = dict(seconds=meta["elapsed_seconds"], starts=len(rows), measured=len(usage),
               counts=dict(Counter(r["status"] for r in rows)), commands=total("commands"),
               steps=total("steps"), multi_step=sum(r["steps"] > 1 for r in rows),
               status_or_list=total("status_or_list"), command_errors=total("failures"),
               input=i, cached=h, uncached=i-h, output=o, total=i+o, reasoning=total("reasoning"),
               hit=h/i if i else None, usd=cost(i, h, o) if len(usage) else None,
               manual_hashes=dict(native), manuals={k:len(v) for k,v in manuals.items()},
               direct_astra=bool(rows) and all(r["direct_astra"] for r in rows),
               changed={k: [r["call"] for r in rows if r[k] is False] for k in
                        ("append_only","tools_equal","options_equal","key_equal","has_key")},
               duplicates=sum(r["snapshots"]>1 for r in rows),
               low_hits=[[r["call"],r["cached"],r["uncached"]] for r in rows[1:]
                         if r["hit"] is not None and r["hit"]<0.8],
               sum_matches_cli=(meta.get("input_tokens"),meta.get("cached"),meta.get("output_tokens"))==(i,h,o))
    dump(target / "trace.json", res)
    print(json.dumps(res, ensure_ascii=False))
    return res


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--output", type=Path)
    opt = p.parse_args()
    export(opt.root, opt.output)
