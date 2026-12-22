"""Tests for Repo Triage ledger, gates, capture-recapture, verdict guards, and integration."""

from __future__ import annotations

import contextlib
import io
import json
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from adt.mcp.server import TOOL_HANDLERS, TOOLS, handle_tool_call
from adt.triage import repo_triage
from adt.cli.doctor import check_repo_triage
from adt.context.token_budget import estimate_tokens
from tests.triage_fixtures import PLANTED, write_clean_repo, write_seeded_repo


def _run_main(argv: list[str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = repo_triage.main(argv)
    return rc, out.getvalue(), err.getvalue()


def _base_record(root: Path, **overrides: Any) -> list[str]:
    opts = {
        "title": "Sample defect",
        "category": "correctness",
        "severity": "P1",
        "confidence": "verified",
        "evidence": "reproduced locally via unit test",
        "location": "app/mod.py:12",
        "round": "1",
        "pass": "A",
    }
    opts.update(overrides)
    argv = ["record", "--root", str(root)]
    for key, opt_val in opts.items():
        if opt_val is not None:
            argv.extend([f"--{key}", str(opt_val)])
    return argv


class TestRepoTriageLedgerAndStatus(unittest.TestCase):
    """Tests 1-18: Ledger persistence, dedupe, validation, yield, and status."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="adt-triage-")
        self.root = Path(self.tmp.name).resolve() / "repo ñ"
        self.root.mkdir(parents=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_01_04_create_dedupe_same_as_and_category_split(self) -> None:
        # 1. First record creates schema-1 ledger and .triage/.gitignore
        rc, out, err = _run_main(_base_record(self.root, title="Exact stock bug", location="inventory/stock.py:14"))
        self.assertEqual(rc, 0, err)
        res1 = json.loads(out)
        self.assertEqual(res1["id"], "F-0001")
        self.assertEqual(res1["action"], "created")
        self.assertTrue((self.root / ".triage" / "ledger.json").is_file())
        self.assertIn("tmp/", (self.root / ".triage" / ".gitignore").read_text(encoding="utf-8"))

        # 2. Normalized location (backslashes, uppercase, different line) -> seen in same round, second pass recorded
        rc, out, _ = _run_main(
            _base_record(self.root, title="Exact stock bug", location="INVENTORY\\STOCK.PY:99", **{"pass": "B"})
        )
        self.assertEqual(rc, 0)
        res2 = json.loads(out)
        self.assertEqual(res2["action"], "seen")
        self.assertEqual(res2["id"], "F-0001")
        ledger = repo_triage.load_ledger(self.root)
        self.assertEqual(len(ledger["findings"]), 1)
        self.assertEqual(len(ledger["findings"][0]["seen"]), 2)

        # 3. --same-as merges differently worded finding
        rc, out, _ = _run_main(
            _base_record(
                self.root,
                title="Completely rephrased bug",
                location="inventory/stock.py:20",
                **{"same-as": "F-0001", "pass": "C"},
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["id"], "F-0001")
        self.assertEqual(len(repo_triage.load_ledger(self.root)["findings"]), 1)

        # 4. Same title in another category creates F-0002
        rc, out, _ = _run_main(
            _base_record(self.root, title="Exact stock bug", category="security", location="inventory/stock.py:14")
        )
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["id"], "F-0002")
        self.assertEqual(len(repo_triage.load_ledger(self.root)["findings"]), 2)

    def test_05_07_known_wontfix_deferred_reopen(self) -> None:
        _run_main(_base_record(self.root, title="Persistent issue", location="a.py:1", **{"round": "1"}))
        # 5. Match in round 2 -> known, yield count stays in round 1 only
        rc, out, _ = _run_main(_base_record(self.root, title="Persistent issue", location="a.py:2", **{"round": "2"}))
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["action"], "known")
        st = repo_triage.compute_status(repo_triage.load_ledger(self.root))
        self.assertEqual([y["new_total"] for y in st["yield_per_round"]], [1])

        # 6-7. wontfix stays closed without new evidence; status change without --new-evidence fails exit 2
        _run_main(["record", "--root", str(self.root), "--id", "F-0001", "--status", "wontfix", "--note", "intended"])
        rc, _, _ = _run_main(["record", "--root", str(self.root), "--id", "F-0001", "--status", "open"])
        self.assertEqual(rc, 2)
        rc, out, _ = _run_main(_base_record(self.root, title="Persistent issue", location="a.py:3", **{"round": "2"}))
        self.assertEqual(json.loads(out)["status"], "wontfix")
        self.assertEqual(json.loads(out)["action"], "known")

        rc, out, _ = _run_main(
            _base_record(
                self.root,
                title="Persistent issue",
                location="a.py:3",
                **{"round": "2", "new-evidence": "reproduced crash with null payload"},
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["action"], "reopened")
        self.assertEqual(json.loads(out)["status"], "reopened")

        # Same guard for deferred
        _run_main(["record", "--root", str(self.root), "--id", "F-0001", "--status", "deferred", "--note", "later"])
        rc, _, _ = _run_main(["record", "--root", str(self.root), "--id", "F-0001", "--status", "reopened"])
        self.assertEqual(rc, 2)
        rc, out, _ = _run_main(
            _base_record(
                self.root,
                title="Persistent issue",
                location="a.py:3",
                **{"round": "3", "new-evidence": "customer hit issue again"},
            )
        )
        self.assertEqual(json.loads(out)["status"], "reopened")

    def test_08_10_hunches_validation_and_corrupt_ledger(self) -> None:
        # 8. Hunch stays out of findings/yield/estimate
        rc, out, _ = _run_main(["record", "--root", str(self.root), "--hunch", "concurrency race?", "--round", "1", "--pass", "A"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["action"], "hunch")
        ledger = repo_triage.load_ledger(self.root)
        st = repo_triage.compute_status(ledger)
        self.assertEqual(st["hunches"], 1)
        self.assertEqual(st["findings"], [])

        # Seed F-0001 so we can snapshot exact bytes before validation failures
        _run_main(_base_record(self.root, title="Anchor", location="x.py:1"))
        ledger_path = self.root / ".triage" / "ledger.json"
        before_bytes = ledger_path.read_bytes()

        # 9. Validation rows leave ledger bytes untouched
        bad_cases: list[tuple[str, list[str]]] = [
            ("bad category", _base_record(self.root, category="bogus")),
            ("bad severity", _base_record(self.root, severity="P9")),
            ("bad confidence", _base_record(self.root, confidence="guess")),
            ("missing evidence", _base_record(self.root, evidence=None)),
            ("short evidence", _base_record(self.root, evidence="12345")),
            ("pass G", _base_record(self.root, **{"pass": "G"})),
            ("unknown id", ["record", "--root", str(self.root), "--id", "F-9999", "--status", "fixed"]),
            ("unknown same-as", _base_record(self.root, **{"same-as": "F-9999"})),
        ]
        for label, argv in bad_cases:
            with self.subTest(label=label):
                rc, _, _ = _run_main(argv)
                self.assertEqual(rc, 2)
                self.assertEqual(ledger_path.read_bytes(), before_bytes)

        # 10. Corrupt JSON & wrong schema leave bytes unchanged and name path
        for label, raw in [("corrupt json", b"{not json"), ("wrong schema", b'{"schema": 2}')]:
            with self.subTest(label=label):
                ledger_path.write_bytes(raw)
                rc, _, err = _run_main(["status", "--root", str(self.root)])
                self.assertEqual(rc, 2)
                self.assertIn(str(ledger_path), err)
                self.assertEqual(ledger_path.read_bytes(), raw)

    def test_11_13_fifty_records_hostile_text_and_id_monotonicity(self) -> None:
        # 11. 50 unique findings
        for idx in range(1, 51):
            rc, _, err = _run_main(
                _base_record(self.root, title=f"Defect number {idx}", location=f"m{idx}.py:{idx}")
            )
            self.assertEqual(rc, 0, err)
        self.assertFalse((self.root / ".triage" / "ledger.json.tmp").exists())
        ledger = repo_triage.load_ledger(self.root)
        self.assertEqual(len(ledger["findings"]), 50)
        self.assertEqual(len({f["id"] for f in ledger["findings"]}), 50)

        # 13. Close F-0001 and verify next id never reuses F-0001
        rc, _, _ = _run_main(["record", "--root", str(self.root), "--id", "F-0001", "--status", "fixed", "--note", "x"])
        self.assertEqual(rc, 0)
        self.assertEqual(repo_triage.load_ledger(self.root)["findings"][0]["history"][-1]["note"], "x")

        # 12. Hostile text: 10,000 char evidence, non-ASCII, newline in title
        rc, out, _ = _run_main(
            _base_record(
                self.root,
                title="Café bug\nsecond line",
                evidence="x" * 10000,
                location="m51.py:1",
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["id"], "F-0051")
        last_item = repo_triage.load_ledger(self.root)["findings"][-1]
        self.assertNotIn("\n", last_item["title"])
        self.assertIn("Café bug", last_item["title"])
        self.assertEqual(len(last_item["evidence"]), 10000)

    def test_14_18_yield_converged_before_round_changes_and_totals(self) -> None:
        # 14-18 mixed ledger verification
        ledger = repo_triage._empty_ledger()
        repo_triage.record_finding(
            ledger,
            {
                "title": "R1 P1 verified",
                "category": "correctness",
                "severity": "P1",
                "confidence": "verified",
                "evidence": "proof of r1 p1 bug",
                "location": "a.py:1",
                "round": 1,
                "pass": "A",
            },
            "2026-12-01T10:00:00Z",
        )
        repo_triage.record_finding(
            ledger,
            {
                "title": "R1 P2 probable",
                "category": "correctness",
                "severity": "P2",
                "confidence": "probable",
                "evidence": "suspicious pattern found",
                "location": "b.py:1",
                "round": 1,
                "pass": "A",
            },
            "2026-12-01T10:05:00Z",
        )
        repo_triage.record_finding(
            ledger,
            {
                "title": "R1 to wontfix",
                "category": "docs-dx",
                "severity": "P3",
                "confidence": "verified",
                "evidence": "typo in guide heading",
                "location": "README.md:1",
                "round": 1,
                "pass": "B",
            },
            "2026-12-01T10:10:00Z",
        )
        repo_triage.record_finding(
            ledger,
            {
                "title": "R1 to deferred",
                "category": "docs-dx",
                "severity": "P3",
                "confidence": "verified",
                "evidence": "missing optional examples",
                "location": "README.md:9",
                "round": 1,
                "pass": "B",
            },
            "2026-12-01T10:12:00Z",
        )
        repo_triage.record_finding(
            ledger,
            {
                "title": "R1 to reopened",
                "category": "security",
                "severity": "P1",
                "confidence": "verified",
                "evidence": "missing auth check in api",
                "location": "api.py:5",
                "round": 1,
                "pass": "B",
            },
            "2026-12-01T10:15:00Z",
        )
        repo_triage.record_finding(
            ledger,
            {"pass_done": True, "round": 1, "pass": "A", "method": "read", "independent": True},
            "2026-12-01T10:00:00Z",
        )
        repo_triage.record_finding(
            ledger,
            {"pass_done": True, "round": 1, "pass": "B", "method": "run", "independent": True},
            "2026-12-01T10:20:00Z",
        )
        # Transition findings AFTER R1 pass A/B start
        repo_triage.record_finding(ledger, {"id": "F-0001", "status": "fixed", "note": "patched"}, "2026-12-01T11:00:00Z")
        repo_triage.record_finding(ledger, {"id": "F-0003", "status": "wontfix", "note": "by design"}, "2026-12-01T11:05:00Z")
        repo_triage.record_finding(ledger, {"id": "F-0004", "status": "deferred", "note": "v2"}, "2026-12-01T11:10:00Z")
        repo_triage.record_finding(
            ledger, {"id": "F-0005", "status": "reopened", "note": "still failing"}, "2026-12-01T11:15:00Z"
        )

        # Round 2 adds a hunch and one verified P3 + 2 passes -> converged True
        repo_triage.record_finding(
            ledger, {"hunch": "maybe slow cache", "round": 2, "pass": "A"}, "2026-12-02T09:00:00Z"
        )
        repo_triage.record_finding(
            ledger,
            {
                "title": "R2 minor P3",
                "category": "docs-dx",
                "severity": "P3",
                "confidence": "verified",
                "evidence": "minor wording polish",
                "location": "docs.md:4",
                "round": 2,
                "pass": "A",
            },
            "2026-12-02T09:05:00Z",
        )
        repo_triage.record_finding(
            ledger,
            {"pass_done": True, "round": 2, "pass": "A", "method": "read", "independent": True},
            "2026-12-02T09:10:00Z",
        )

        # 15a: 1 closed pass in latest round -> converged False
        st_one_pass = repo_triage.compute_status(ledger)
        self.assertFalse(st_one_pass["converged"])

        # 15b: 2 closed passes with only P3 in round 2 -> converged True
        repo_triage.record_finding(
            ledger,
            {"pass_done": True, "round": 2, "pass": "B", "method": "run", "independent": True},
            "2026-12-02T09:20:00Z",
        )
        st_two_pass = repo_triage.compute_status(ledger)
        self.assertTrue(st_two_pass["converged"])

        # 17: changes_since_last_round
        self.assertEqual(
            st_two_pass["changes_since_last_round"],
            {"fixed": ["F-0001"], "wontfix": ["F-0003"], "deferred": ["F-0004"], "reopened": ["F-0005"]},
        )

        # 18: counts add up
        self.assertEqual(sum(st_two_pass["by_status"].values()), len(ledger["findings"]))
        self.assertEqual(
            sum(st_two_pass["open_by_severity"].values()),
            st_two_pass["by_status"]["open"] + st_two_pass["by_status"]["reopened"],
        )

        # 14: new_verified excludes probable
        self.assertEqual(st_two_pass["yield_per_round"][0]["new_total"], 5)
        self.assertEqual(st_two_pass["yield_per_round"][0]["new_verified"]["P2"], 0)

        # 16: --before-round 2 hides R2 items and sets next_round=2
        st_before = repo_triage.compute_status(ledger, before_round=2)
        self.assertEqual(st_before["next_round"], 2)
        self.assertEqual(st_before["hunches"], 0)
        self.assertEqual(len(st_before["findings"]), 5)

        # 15c: new verified P2 in latest round sets converged=False even if fixed immediately
        repo_triage.record_finding(
            ledger,
            {
                "title": "R2 fixed P2",
                "category": "correctness",
                "severity": "P2",
                "confidence": "verified",
                "evidence": "verified off-by-one bug",
                "location": "c.py:8",
                "round": 2,
                "pass": "B",
            },
            "2026-12-02T09:30:00Z",
        )
        repo_triage.record_finding(ledger, {"id": "F-0007", "status": "fixed"}, "2026-12-02T09:31:00Z")
        self.assertFalse(repo_triage.compute_status(ledger)["converged"])


class TestRepoTriageEstimate(unittest.TestCase):
    """Tests 19-22: Capture-recapture math and edge guards."""

    def test_19_estimate_reference_table(self) -> None:
        rows = [
            (7, 6, 4, True, 10.5, 10.2, [9.0, 13.13], 1.5, ""),
            (5, 5, 5, True, 5.0, 5.0, [5.0, 5.0], 0.0, ""),
            (3, 3, 1, True, 9.0, 7.0, [5.0, 11.53], 4.0, ""),
            (10, 10, 0, False, None, None, None, None, "zero overlap"),
            (2, 9, 2, False, None, None, None, None, "tiny sample"),
            (0, 0, 0, False, None, None, None, None, "no verified findings"),
            (3, 0, 0, False, None, None, None, None, "zero overlap"),
        ]
        for n1, n2, overlap, meaningful, lp, chap, ci, undisc, reason_prefix in rows:
            with self.subTest(n1=n1, n2=n2, overlap=overlap):
                res = repo_triage.estimate_population(n1, n2, overlap)
                self.assertEqual(res["meaningful"], meaningful)
                self.assertEqual(res["lincoln_petersen"], lp)
                self.assertEqual(res["chapman"], chap)
                self.assertEqual(res["ci95"], ci)
                self.assertEqual(res["undiscovered_estimate"], undisc)
                if reason_prefix:
                    self.assertTrue(res["reason"].startswith(reason_prefix))

        with self.assertRaises(ValueError):
            repo_triage.estimate_population(2, 3, 4)

    def test_20_22_estimate_round_filters_and_independence(self) -> None:
        ledger = repo_triage._empty_ledger()
        repo_triage.record_finding(
            ledger,
            {"pass_done": True, "round": 1, "pass": "A", "method": "read", "independent": True},
            "2026-12-01T10:00:00Z",
        )
        # 21: single pass
        est1 = repo_triage.estimate_round(ledger)
        self.assertFalse(est1["meaningful"])
        self.assertEqual(est1["reason"], "fewer than 2 completed passes")

        # Close B with independent=False
        repo_triage.record_finding(
            ledger,
            {"pass_done": True, "round": 1, "pass": "B", "method": "run", "independent": False},
            "2026-12-01T10:10:00Z",
        )
        # 20 & 22: add 3 shared verified findings, 1 probable (excluded), 1 gate finding (excluded)
        for idx in range(3):
            for pl in ("A", "B"):
                repo_triage.record_finding(
                    ledger,
                    {
                        "title": f"Verified shared {idx}",
                        "category": "correctness",
                        "severity": "P1",
                        "confidence": "verified",
                        "evidence": f"verified bug {idx} evidence",
                        "location": f"f{idx}.py:1",
                        "round": 1,
                        "pass": pl,
                    },
                    "2026-12-01T10:05:00Z",
                )
        repo_triage.record_finding(
            ledger,
            {
                "title": "Probable ignored",
                "category": "correctness",
                "severity": "P2",
                "confidence": "probable",
                "evidence": "not yet reproduced",
                "location": "g.py:1",
                "round": 1,
                "pass": "A",
            },
            "2026-12-01T10:06:00Z",
        )
        repo_triage.record_finding(
            ledger,
            {
                "title": "Gate failed: tests",
                "category": "correctness",
                "severity": "P1",
                "confidence": "verified",
                "evidence": "gate tests failed in pass G",
                "location": "gate:tests",
                "round": 1,
                "pass": "G",
                "_allow_gate_pass": True,
            },
            "2026-12-01T10:07:00Z",
        )
        est2 = repo_triage.estimate_round(ledger)
        self.assertTrue(est2["meaningful"])
        self.assertEqual((est2["n1"], est2["n2"], est2["overlap"]), (3, 3, 3))
        self.assertFalse(est2["independent"])
        self.assertIn("lower bound", est2["note"])


class TestRepoTriageGates(unittest.TestCase):
    """Tests 23-32: Gate runner error handling, binary decoding, truncation, fixtures."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="adt-triage-gates-")
        self.root = Path(self.tmp.name) / "ws ñ"
        self.root.mkdir(parents=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _write_gates_cfg(self, gates_map: dict[str, Any]) -> None:
        cfg_dir = self.root / ".triage"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        (cfg_dir / "gates.json").write_text(json.dumps({"gates": gates_map}), encoding="utf-8")

    def test_23_28_gate_runner_edge_cases(self) -> None:
        # 23. Nonexistent binary -> error, exit 1
        self._write_gates_cfg({"tests": {"cmd": ["definitely_nonexistent_binary_xyz_123"]}})
        rc, out, _ = _run_main(["gates", "--root", str(self.root), "--only", "tests"])
        self.assertEqual(rc, 1)
        data = json.loads(out)
        self.assertEqual(data["gates"][0]["status"], "error")

        # 24. Timeout -> status timeout, finishes quickly
        self._write_gates_cfg({"tests": {"cmd": [sys.executable, "-c", "import time; time.sleep(30)"]}})
        started = time.monotonic()
        rc, out, _ = _run_main(["gates", "--root", str(self.root), "--only", "tests", "--timeout", "1"])
        self.assertLess(time.monotonic() - started, 15.0)
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out)["gates"][0]["status"], "timeout")

        # 25. Binary \xff\xfe output -> pass, tail is str
        self._write_gates_cfg(
            {"tests": {"cmd": [sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'\\xff\\xfeok\\n')"]}}
        )
        rc, out, _ = _run_main(["gates", "--root", str(self.root), "--only", "tests"])
        self.assertEqual(rc, 0)
        tail = json.loads(out)["gates"][0]["tail"]
        self.assertIsInstance(tail, str)

        # 26. 100 ANSI lines -> <= 15 lines, <= 1500 chars, no escape
        self._write_gates_cfg(
            {
                "tests": {
                    "cmd": [
                        sys.executable,
                        "-c",
                        "for i in range(100): print(f'\\x1b[31mline {i} ' + 'x'*140 + '\\x1b[0m')",
                    ]
                }
            }
        )
        rc, out, _ = _run_main(["gates", "--root", str(self.root), "--only", "tests"])
        tail = json.loads(out)["gates"][0]["tail"]
        self.assertLessEqual(len(tail.splitlines()), 15)
        self.assertLessEqual(len(tail), 1500)
        self.assertNotIn("\x1b", tail)

        # 27-28, 30: --only unknown -> exit 2; skip & custom gate
        rc, _, _ = _run_main(["gates", "--root", str(self.root), "--only", "nope"])
        self.assertEqual(rc, 2)
        self._write_gates_cfg(
            {
                "tests": {"skip": "disabled intentionally"},
                "secrets": {"cmd": [sys.executable, "-c", "print('ok')"]},
                "custom_e2e": {"cmd": [sys.executable, "-c", "print('custom ok')"]},
            }
        )
        rc, out, _ = _run_main(["gates", "--root", str(self.root), "--only", "tests,secrets,custom_e2e"])
        self.assertEqual(rc, 0)
        payload = json.loads(out)
        self.assertTrue(payload["ok"])
        self.assertEqual([g["name"] for g in payload["gates"]], ["tests", "secrets", "custom_e2e"])
        self.assertEqual(payload["gates"][0]["reason"], "disabled intentionally")

    def test_29_gates_record_upserts_and_closes(self) -> None:
        self._write_gates_cfg({"tests": {"cmd": [sys.executable, "-c", "import sys; print('boom'); sys.exit(1)"]}})
        rc, out, _ = _run_main(["gates", "--root", str(self.root), "--only", "tests", "--record", "--round", "1"])
        self.assertEqual(rc, 1)
        p1 = json.loads(out)
        self.assertEqual(p1["recorded"], ["F-0001"])

        # Running again adds no second finding
        _run_main(["gates", "--root", str(self.root), "--only", "tests", "--record", "--round", "1"])
        ledger = repo_triage.load_ledger(self.root)
        self.assertEqual(len(ledger["findings"]), 1)
        self.assertEqual(ledger["findings"][0]["pass"], "G")
        self.assertEqual(ledger["findings"][0]["location"], "gate:tests")

        # Passing in round 2 closes finding as fixed
        self._write_gates_cfg({"tests": {"cmd": [sys.executable, "-c", "print('ok')"]}})
        rc, _, _ = _run_main(["gates", "--root", str(self.root), "--only", "tests", "--record", "--round", "2"])
        self.assertEqual(rc, 0)
        self.assertEqual(repo_triage.load_ledger(self.root)["findings"][0]["status"], "fixed")

    def test_31_32_seeded_and_clean_fixtures(self) -> None:
        seeded = self.root / "seeded ñ"
        clean = self.root / "clean ñ"
        write_seeded_repo(seeded)
        write_clean_repo(clean)

        # 31-32 seeded: single JSON object stdout, 3 fails, exit 1
        rc, out, _ = _run_main(["gates", "--root", str(seeded), "--only", "tests,secrets,deps"])
        self.assertEqual(rc, 1)
        s_data = json.loads(out)
        self.assertEqual([g["status"] for g in s_data["gates"]], ["fail", "fail", "fail"])

        # Clean: tests, secrets, deps -> 3 pass, exit 0; lint -> pass
        rc, out, _ = _run_main(["gates", "--root", str(clean), "--only", "tests,secrets,deps"])
        self.assertEqual(rc, 0)
        self.assertEqual([g["status"] for g in json.loads(out)["gates"]], ["pass", "pass", "pass"])

        rc, out, _ = _run_main(["gates", "--root", str(clean), "--only", "lint"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["gates"][0]["status"], "pass")


class TestRepoTriageVerdictsAndIntegration(unittest.TestCase):
    """Tests 33-45: Verdict guards, simulations, MCP, CLI, Doctor, Template, Skill."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="adt-triage-ver-")
        self.root = Path(self.tmp.name) / "ws ñ"
        self.root.mkdir(parents=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_33_empty_ledger_refuses_all_verdicts(self) -> None:
        self.assertIsNone(repo_triage.suggest_verdict(repo_triage.verdict_facts(repo_triage._empty_ledger())))
        for v in ("CONTINUE", "TARGETED", "DIMINISHING", "DONE"):
            with self.subTest(verdict=v):
                rc, _, _ = _run_main(["verdict-template", "--root", str(self.root), "--verdict", v])
                self.assertEqual(rc, 3)

    def test_34_seeded_simulation(self) -> None:
        write_seeded_repo(self.root)
        rc, _, _ = _run_main(["gates", "--root", str(self.root), "--only", "tests,secrets,deps", "--record", "--round", "1"])
        self.assertEqual(rc, 1)
        for item in PLANTED[0:7]:
            _run_main(
                _base_record(
                    self.root,
                    title=item["title"],
                    category=item["category"],
                    severity=item["severity"],
                    confidence="verified",
                    evidence=f"Found pattern {item['needle']}",
                    location=item["file"],
                    **{"round": "1", "pass": "A"},
                )
            )
        for item in PLANTED[3:10]:
            _run_main(
                _base_record(
                    self.root,
                    title=item["title"],
                    category=item["category"],
                    severity=item["severity"],
                    confidence="verified",
                    evidence=f"Verified pattern {item['needle']}",
                    location=item["file"],
                    **{"round": "1", "pass": "B"},
                )
            )
        _run_main(["record", "--root", str(self.root), "--pass-done", "--round", "1", "--pass", "A", "--method", "static"])
        _run_main(["record", "--root", str(self.root), "--pass-done", "--round", "1", "--pass", "B", "--method", "runtime"])

        est = repo_triage.estimate_round(repo_triage.load_ledger(self.root))
        self.assertEqual((est["n1"], est["n2"], est["overlap"], est["meaningful"]), (7, 7, 4, True))
        self.assertEqual(repo_triage.suggest_verdict(repo_triage.verdict_facts(repo_triage.load_ledger(self.root))), "CONTINUE")

        rc, _, err = _run_main(["verdict-template", "--root", str(self.root), "--verdict", "DONE"])
        self.assertEqual(rc, 3)
        self.assertIn("gate", err.lower())
        rc, _, _ = _run_main(["verdict-template", "--root", str(self.root), "--verdict", "DIMINISHING"])
        self.assertEqual(rc, 3)
        rc, out, _ = _run_main(["verdict-template", "--root", str(self.root), "--verdict", "CONTINUE"])
        self.assertEqual(rc, 0)
        table_rows = [ln for ln in out.splitlines() if ln.startswith("| F-")]
        self.assertEqual(table_rows[0].split("|")[2].strip(), "P0")

    def test_35_clean_simulation(self) -> None:
        write_clean_repo(self.root)
        rc, _, _ = _run_main(["gates", "--root", str(self.root), "--only", "tests,secrets,deps", "--record", "--round", "1"])
        self.assertEqual(rc, 0)
        _run_main(["record", "--root", str(self.root), "--pass-done", "--round", "1", "--pass", "A", "--method", "read"])
        _run_main(["record", "--root", str(self.root), "--pass-done", "--round", "1", "--pass", "B", "--method", "test"])

        rc, out, _ = _run_main(["verdict-template", "--root", str(self.root)])
        self.assertEqual(rc, 0)
        self.assertIn("This repo is in a good state; additional work would add little.", out)
        self.assertIn("## What was checked", out)
        for v in ("CONTINUE", "TARGETED"):
            rc, _, _ = _run_main(["verdict-template", "--root", str(self.root), "--verdict", v])
            self.assertEqual(rc, 3)
        est = repo_triage.estimate_round(repo_triage.load_ledger(self.root))
        self.assertFalse(est["meaningful"])
        self.assertEqual(est["reason"], "no verified findings in either pass")

    def test_36_40_targeted_diminishing_refusals_and_sections(self) -> None:
        write_clean_repo(self.root)
        _run_main(["gates", "--root", str(self.root), "--only", "tests,secrets,deps", "--record", "--round", "1"])
        # Pass 1 has P1 + 2 P3; Round 2 converges passes
        _run_main(_base_record(self.root, title="Real bug", severity="P1", location="x.py:1", **{"round": "1"}))
        _run_main(_base_record(self.root, title="Nit one", severity="P3", location="y.py:1", **{"round": "1"}))
        _run_main(_base_record(self.root, title="Nit two", severity="P3", location="z.py:1", **{"round": "1"}))
        _run_main(["record", "--root", str(self.root), "--pass-done", "--round", "1", "--pass", "A", "--method", "read"])
        _run_main(["record", "--root", str(self.root), "--pass-done", "--round", "1", "--pass", "B", "--method", "run"])

        # 36. One open verified P1 + 2 P3 -> TARGETED
        self.assertEqual(repo_triage.suggest_verdict(repo_triage.verdict_facts(repo_triage.load_ledger(self.root))), "TARGETED")
        rc, out, _ = _run_main(["verdict-template", "--root", str(self.root), "--verdict", "TARGETED"])
        self.assertEqual(rc, 0)
        self.assertIn("| F-0001 | P1 |", out.split("## Not doing, and why")[0])
        not_doing = out.split("## Not doing, and why")[1]
        self.assertIn("F-0002", not_doing)
        self.assertIn("F-0003", not_doing)
        for heading in ("## Evidence", "## Not checked", "## Confidence", "## Cost against benefit"):
            self.assertIn(heading, out)

        # 40. --include limits Doing table
        _run_main(_base_record(self.root, title="Extra P2", severity="P2", location="q.py:1", **{"round": "1"}))
        rc, out_inc, _ = _run_main(
            ["verdict-template", "--root", str(self.root), "--verdict", "TARGETED", "--include", "F-0004"]
        )
        self.assertEqual(rc, 0)
        doing_sec = out_inc.split("## Not doing, and why")[0]
        self.assertIn("F-0004", doing_sec)
        self.assertNotIn("F-0001", doing_sec)

        # 37. Close P1 and P2, keep P3 open -> DIMINISHING suggested, DONE allowed
        _run_main(["record", "--root", str(self.root), "--id", "F-0001", "--status", "fixed"])
        _run_main(["record", "--root", str(self.root), "--id", "F-0004", "--status", "fixed"])
        _run_main(["gates", "--root", str(self.root), "--only", "tests,secrets,deps", "--record", "--round", "2"])
        _run_main(["record", "--root", str(self.root), "--pass-done", "--round", "2", "--pass", "A", "--method", "read"])
        _run_main(["record", "--root", str(self.root), "--pass-done", "--round", "2", "--pass", "B", "--method", "run"])
        self.assertEqual(
            repo_triage.suggest_verdict(repo_triage.verdict_facts(repo_triage.load_ledger(self.root))), "DIMINISHING"
        )
        rc, _, _ = _run_main(["verdict-template", "--root", str(self.root), "--verdict", "DONE"])
        self.assertEqual(rc, 0)

        # 38. DONE refused when tests skipped, 1 pass closed, or R2 has verified P2
        _run_main(_base_record(self.root, title="New P2", severity="P2", location="k.py:1", **{"round": "2"}))
        rc, _, _ = _run_main(["verdict-template", "--root", str(self.root), "--verdict", "DONE"])
        self.assertEqual(rc, 3)

        r3 = self.root / "r3"
        write_clean_repo(r3)
        _run_main(["gates", "--root", str(r3), "--only", "secrets,deps", "--record", "--round", "1"])
        _run_main(["record", "--root", str(r3), "--pass-done", "--round", "1", "--pass", "A", "--method", "read"])
        _run_main(["record", "--root", str(r3), "--pass-done", "--round", "1", "--pass", "B", "--method", "run"])
        rc, out_skip, _ = _run_main(["verdict-template", "--root", str(r3), "--verdict", "DONE"])
        self.assertEqual(rc, 3)

        r4 = self.root / "r4"
        write_clean_repo(r4)
        _run_main(["gates", "--root", str(r4), "--only", "tests,secrets,deps", "--record", "--round", "1"])
        _run_main(["record", "--root", str(r4), "--pass-done", "--round", "1", "--pass", "A", "--method", "read"])
        rc, _, _ = _run_main(["verdict-template", "--root", str(r4), "--verdict", "DONE"])
        self.assertEqual(rc, 3)
        # 39: check skipped gate rendering when build/typecheck skipped
        _run_main(["gates", "--root", str(r4), "--record", "--round", "1"])
        _run_main(["record", "--root", str(r4), "--pass-done", "--round", "1", "--pass", "B", "--method", "run"])
        rc, out_full, _ = _run_main(["verdict-template", "--root", str(r4), "--verdict", "DONE"])
        self.assertEqual(rc, 0)
        self.assertIn("## Not checked", out_full)
        self.assertIn("typecheck:", out_full)

    def test_41_45_integration_cli_doctor_template_skill(self) -> None:
        # 41. MCP registration + call
        tool_map = {t["name"]: t for t in TOOLS}
        for name in ("repo_triage_run_gates", "repo_triage_record", "repo_triage_verdict"):
            self.assertIn(name, tool_map)
            self.assertIn(name, TOOL_HANDLERS)
            self.assertLessEqual(len(tool_map[name]["description"]), 70)

        rec_res = handle_tool_call(
            "repo_triage_record",
            {
                "target": str(self.root),
                "title": "MCP recorded bug",
                "category": "correctness",
                "severity": "P1",
                "confidence": "verified",
                "evidence": "reproduced via mcp handle_tool_call",
                "location": "mod.py:4",
                "round": 1,
                "pass": "A",
            },
        )
        self.assertEqual(json.loads(rec_res[0]["text"])["id"], "F-0001")
        ver_res = handle_tool_call("repo_triage_verdict", {"target": str(self.root)})
        ver_obj = json.loads(ver_res[0]["text"])
        self.assertEqual(set(ver_obj.keys()), {"status", "estimate", "verdict"})
        br_res = handle_tool_call("repo_triage_verdict", {"target": str(self.root), "before_round": 1})
        br_obj = json.loads(br_res[0]["text"])
        self.assertEqual(br_obj["next_round"], 1)

        # 42. CLI and wrappers
        cli_proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "cli.py"), "repo-triage", "status", "--root", str(self.root)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(cli_proc.returncode, 0, cli_proc.stderr)
        self.assertNotIn(b"\r", (REPO_ROOT / "bin" / "adt").read_bytes())
        self.assertTrue((REPO_ROOT / "bin" / "adt.cmd").is_file())

        # 43. doctor check_repo_triage
        fresh_cwd = self.root / "fresh_cwd"
        fresh_cwd.mkdir()
        ok_lines = check_repo_triage(REPO_ROOT, fresh_cwd)
        self.assertEqual(sum(1 for ln in ok_lines if "[OK]" in ln), 4)
        self.assertTrue(any("No .triage/ledger.json" in ln for ln in ok_lines))
        empty_root = self.root / "empty_repo"
        empty_root.mkdir()
        warn_lines = check_repo_triage(empty_root, empty_root)
        self.assertGreaterEqual(sum(1 for ln in warn_lines if "[WARN]" in ln), 4)

        # 44. Template rule checks
        tpl_text = (REPO_ROOT / "templates" / "INSTRUCTIONS_TEMPLATE.md").read_text(encoding="utf-8")
        self.assertIn("# Repo Triage", tpl_text)
        self.assertNotIn("blanket-fix", tpl_text)
        section = tpl_text.split("# Repo Triage", 1)[1].split("# ", 1)[0].strip()
        self.assertLessEqual(len(section.splitlines()), 5)
        self.assertLessEqual(estimate_tokens(section)["tokens"], 150)

        # 45. Skill triggers, scoped examples, verdict words
        skill_text = (REPO_ROOT / "skills" / "repo-triage" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("name: repo-triage", skill_text)
        desc_match = re.search(r"^description:\s*(.+)$", skill_text, re.MULTILINE)
        self.assertIsNotNone(desc_match)
        desc = desc_match.group(1).strip()
        first_sentence = desc.split(".")[0] + "."
        self.assertLessEqual(len(first_sentence), 80)
        for phrase in (
            "audit",
            "what's wrong with this repo",
            "find and fix problems",
            "improve this repo",
            "harden",
            "clean up",
            "what else should we do",
            "is this done",
            "keep going",
            "another pass",
            "fix this failing test",
            "add flag X",
        ):
            self.assertIn(phrase, desc)
        for word in ("CONTINUE", "TARGETED", "DIMINISHING", "DONE"):
            self.assertIn(word, skill_text)
        self.assertIn("This repo is in a good state; additional work would add little.", skill_text)


if __name__ == "__main__":
    unittest.main()
