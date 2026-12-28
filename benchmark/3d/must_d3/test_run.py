"""Small offline regression tests for the benchmark harness."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from run import HERE, REPO, accounting, asset_files, command
from trace_fast import cost, prefix, regressions
from versions_fast import select


class PublishedResultsTests(unittest.TestCase):
    def test_benchmark_locates_the_native_manual(self):
        manual = REPO / "crates/runtime/src/runtime_prompt/native_3d/prompt_identity.json"
        self.assertEqual(json.loads(manual.read_text(encoding="utf8"))["id"], "native_3d")

    def test_fast_series_follows_the_retention_rule(self):
        series = HERE.parent / "Fast-D3-5"
        report = json.loads((series / "summary.json").read_text(encoding="utf8"))
        baseline = json.loads((HERE.parent / "D3-260-01/comparison.json").read_text(encoding="utf8"))
        ref = dict(seconds=baseline["elapsed_seconds"]["tura"],
                   usd=cost(*(baseline[key]["tura"] for key in ("input_tokens", "cached", "output_tokens"))))
        kept = "base"
        with (series / "summary.csv").open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 5)
        for i, (row, stats) in enumerate(zip(rows, report["rounds"], strict=True), 1):
            self.assertEqual(row, {key: str(value) for key, value in stats.items()})
            self.assertEqual(stats["round"], f"r{i}")
            self.assertEqual(stats["reference"], kept)
            self.assertEqual(stats["total"], stats["input"] + stats["output"])
            self.assertAlmostEqual(stats["usd"], cost(stats["input"], stats["cached"], stats["output"]))
            decision = json.loads((series / f"r{i}/decision.json").read_text(encoding="utf8"))
            self.assertEqual(decision["regressions"], regressions(stats, ref))
            self.assertEqual(decision["keep"], stats["checks"] and not decision["regressions"])
            if decision["keep"]:
                kept, ref = stats["round"], stats
            self.assertEqual(decision["kept"], kept)
        self.assertEqual(report["selected"], kept)


class RunnerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_fast_only_preloads_requested_manuals(self):
        env = {"PATH": ""}
        cmd = command("tura", self.root, self.root, env, "tura_exec", None,
                      profile="fast", manuals="native_3d,editorial")
        self.assertEqual(cmd[cmd.index("--agent") + 1], "fast")
        self.assertEqual(env["TURA_INITIAL_TASK_TYPES"], "native_3d,editorial")
        command("tura", self.root, self.root, env, "tura_exec", None)
        self.assertNotIn("TURA_INITIAL_TASK_TYPES", env)

    def test_gate_uses_strict_threshold_and_independent_metrics(self):
        self.assertAlmostEqual(cost(6456121, 5786152, 56153), 9.9203328)
        self.assertAlmostEqual(cost(8191722, 8080265, 49277), 6.094842)
        with self.assertRaises(ValueError):
            cost(8, 12, 0)
        ref = dict(seconds=100, usd=2)
        self.assertFalse(regressions(dict(seconds=105, usd=2.10), ref))
        self.assertEqual(regressions(dict(seconds=30, usd=2.10001), ref), ["usd"])
        self.assertEqual(regressions(dict(seconds=105.001, usd=1), ref), ["seconds"])

    def test_prefix_detects_duplicated_context(self):
        initial = dict(messages=["snapshot", "environment", "request"])
        self.assertEqual(prefix(initial, dict(messages=initial["messages"] + ["tools"])), 3)
        self.assertEqual(prefix(initial, dict(messages=initial["messages"][:2] + initial["messages"])), 2)

    def test_rollback_restores_only_the_experiment_and_refuses_other_edits(self):
        series = self.root / "series"
        repo = self.root / "repo"
        (series / "r2").mkdir(parents=True)
        (repo / "crates").mkdir(parents=True)
        target = repo / "crates/manual.md"
        for version in ("r1", "r2"):
            with zipfile.ZipFile(series / (version + ".zip"), "w") as z:
                z.writestr("crates/manual.md", version)
        (series / "r2/decision.json").write_text(json.dumps(
            dict(round="r2", parent="r1", kept="r1", keep=False)))
        target.write_bytes(b"external edit")
        with self.assertRaises(RuntimeError):
            select(series, "r2", repo)
        self.assertEqual(target.read_bytes(), b"external edit")
        target.write_bytes(b"r2")
        select(series, "r2", repo)
        self.assertEqual(target.read_bytes(), b"r1")

    def test_only_initial_customer_files_are_copied(self):
        raw = ["list.xlsx", "brief.txt", "map.pdf", "logo1.pdf", "logo2.pdf"]
        with zipfile.ZipFile(self.root / "MUST3月意大利展.zip", "w") as z:
            for name in raw + ["old.blend", "answer.png", "walk.mp4", "__MACOSX/old.pdf"]:
                z.writestr(name, name)
        (self.root / "screenshot.png").write_text("old screenshot")
        asset_files(self.root, self.root / "inputs")
        self.assertEqual(sorted(raw), sorted(p.name for p in (self.root / "inputs").iterdir()))

    def test_cache_and_reasoning_are_not_double_counted(self):
        events = self.root / "events.jsonl"
        usage = {"input_tokens": 100, "cached_input_tokens": 75, "output_tokens": 20,
                 "reasoning_output_tokens": 8, "total_tokens": 120}
        record = json.dumps({"type": "turn.completed", "usage": usage})
        events.write_text("diagnostic\n" + record + "\n" + record + "\n")
        result = accounting(events)
        self.assertEqual(result["total"], 240)
        self.assertEqual(result["uncached_plus_output"], 90)
        self.assertEqual(result["cached"], 150)

    def test_missing_usage_stays_unknown(self):
        events = self.root / "events.jsonl"
        events.write_text('{"type":"turn.failed"}\n')
        self.assertNotIn("total", accounting(events))
        events.write_text('{"type":"turn.completed","status":"failed",'
                          '"usage":{"input_tokens":0,"output_tokens":0}}\n')
        self.assertNotIn("total", accounting(events))

    def test_tura_uses_router_and_pinned_model(self):
        env = {"PATH": ""}
        cmd = command("tura", self.root, self.root, env, "tura_exec", "workspace-write")
        self.assertNotIn("--embedded", cmd)
        self.assertIn("codex/gpt-6.3-astra", cmd)
        self.assertIn("high", cmd)
        self.assertEqual(env["TURA_SESSION_ACCELERATION_ENABLED"], "0")


if __name__ == "__main__":
    unittest.main()
