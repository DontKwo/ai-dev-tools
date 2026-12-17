#!/usr/bin/env python3
"""Benchmark true/false positive and negative rates for linter rules against tests/rule_samples."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

from scripts.ai_linter import _check_noqa_in_file, scan_file
from scripts.linter_catalog import LEGEND
from scripts.polyglot_rules import detect_polyglot_unused_imports

SAMPLES_ROOT = Path(__file__).resolve().parent / "rule_samples"


@dataclass
class RuleAccuracyRow:
    """Measured confusion matrix counts for one rule code."""

    rule_code: int
    true_pos: int = 0
    false_neg: int = 0
    false_pos: int = 0
    true_neg: int = 0

    def precision_pct(self) -> float:
        denom = self.true_pos + self.false_pos
        return (100.0 * self.true_pos / denom) if denom > 0 else 100.0

    def recall_pct(self) -> float:
        denom = self.true_pos + self.false_neg
        return (100.0 * self.true_pos / denom) if denom > 0 else 100.0


def _scan_sample_file(sample_path: Path, scratch_dir: Path) -> set[int]:
    real_name = sample_path.name[:-len(".sample")] if sample_path.name.endswith(".sample") else sample_path.name
    target = scratch_dir / real_name
    target.write_text(sample_path.read_text(encoding="utf-8"), encoding="utf-8")
    violations: list[tuple[Path, int, int]] = []
    os.environ["AI_LINTER_NO_GLOBAL"] = "1"
    try:
        scan_file(target, violations)
        detect_polyglot_unused_imports([target], _check_noqa_in_file, violations)
    finally:
        os.environ.pop("AI_LINTER_NO_GLOBAL", None)
    return {code for _, _, code in violations}


def evaluate_rule_samples(samples_root: Path = SAMPLES_ROOT) -> list[RuleAccuracyRow]:
    """Evaluate all tests/rule_samples/rule_XX fixtures and return sorted rows."""
    rows: list[RuleAccuracyRow] = []
    for rule_dir in sorted(samples_root.glob("rule_*")):
        if not rule_dir.is_dir():
            continue
        rule_code = int(rule_dir.name.split("_", 1)[1])
        row = RuleAccuracyRow(rule_code=rule_code)
        scratch_dir = Path(tempfile.mkdtemp(prefix=f"rule_{rule_code:02d}_"))
        try:
            for sample_file in sorted(rule_dir.iterdir()):
                if not sample_file.is_file():
                    continue
                codes = _scan_sample_file(sample_file, scratch_dir)
                fired = rule_code in codes
                if sample_file.name.startswith("pos_"):
                    if fired:
                        row.true_pos += 1
                    else:
                        row.false_neg += 1
                elif sample_file.name.startswith("neg_"):
                    if fired:
                        row.false_pos += 1
                    else:
                        row.true_neg += 1
        finally:
            shutil.rmtree(scratch_dir, ignore_errors=True)
        rows.append(row)
    return rows


def format_accuracy_table(rows: list[RuleAccuracyRow]) -> str:
    """Render measured per-rule accuracy counts as a Markdown table."""
    lines = [
        "| Rule | Description | TP | FN | FP | TN | Precision | Recall |",
        "|:---:|:---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        summary = LEGEND.get(row.rule_code, f"Rule {row.rule_code}").split(". ", 1)[0].rstrip(".")
        lines.append(
            f"| **{row.rule_code}** | {summary} | {row.true_pos} | {row.false_neg} | "
            f"{row.false_pos} | {row.true_neg} | {row.precision_pct():.0f}% | {row.recall_pct():.0f}% |"
        )
    return "\n".join(lines)


class TestRuleAccuracy(unittest.TestCase):
    """Verify positive triggers and negative look-alikes across core linter rules."""

    def test_twenty_rules_meet_minimum_sample_counts_and_accuracy(self) -> None:
        rows = evaluate_rule_samples()
        self.assertGreaterEqual(len(rows), 20)
        for row in rows:
            with self.subTest(rule=row.rule_code):
                self.assertGreaterEqual(row.true_pos + row.false_neg, 3)
                self.assertGreaterEqual(row.true_neg + row.false_pos, 3)
                self.assertEqual(row.false_neg, 0, f"Rule {row.rule_code} missed {row.false_neg} positive sample(s)")
                self.assertEqual(row.false_pos, 0, f"Rule {row.rule_code} misfired on {row.false_pos} negative sample(s)")

    def test_format_accuracy_table_contains_all_evaluated_rules(self) -> None:
        rows = evaluate_rule_samples()
        table = format_accuracy_table(rows)
        self.assertIn("| Rule | Description | TP | FN | FP | TN |", table)
        for row in rows:
            self.assertIn(f"| **{row.rule_code}** |", table)


if __name__ == "__main__":
    measured_rows = evaluate_rule_samples()
    sys.stdout.write(format_accuracy_table(measured_rows) + "\n")
    unittest.main(verbosity=1)
