"""Triage verdict computation and Markdown report rendering."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from adt.paths import get_linter_script, get_package_dir, module_argv

from adt.triage.triage_models import ALLOWED_SEVERITIES, COST_RANK, DEFAULT_GATE_NAMES, SEVERITY_RANK
from adt.triage.triage_status import _is_converged, _latest_round_in, _newest_gates_entry, compute_status, estimate_round

def verdict_facts(ledger: dict[str, Any]) -> dict[str, Any]:
    """Compute the objective boolean/numeric facts that gate verdict availability."""
    latest_round = _latest_round_in(ledger)
    gate_entry = _newest_gates_entry(ledger, latest_round) if latest_round > 0 else None
    gates_run = gate_entry is not None
    gates_bad = 0
    tests_passed = False
    if gate_entry is not None:
        for res in gate_entry.get("results", []):
            st = str(res.get("status", ""))
            if st in ("fail", "error", "timeout"):
                gates_bad += 1
            if res.get("name") == "tests" and st == "pass":
                tests_passed = True

    open_p0_p1 = 0
    open_p0_p2 = 0
    open_minor = 0
    for item in ledger.get("findings", []):
        if item.get("status") not in ("open", "reopened"):
            continue
        if item.get("confidence") == "verified":
            sev = item.get("severity")
            if sev in ("P0", "P1"):
                open_p0_p1 += 1
            if sev in ("P0", "P1", "P2"):
                open_p0_p2 += 1
            elif sev == "P3":
                open_minor += 1
        else:
            open_minor += 1

    passes_latest = len({p.get("pass") for p in ledger.get("passes", []) if int(p.get("round", 0)) == latest_round})
    est = estimate_round(ledger)
    undiscovered = est["undiscovered_estimate"] if est.get("meaningful") else None

    return {
        "latest_round": latest_round,
        "gates_run": gates_run,
        "gates_bad": gates_bad,
        "tests_passed": tests_passed,
        "open_p0_p1": open_p0_p1,
        "open_p0_p2": open_p0_p2,
        "open_minor": open_minor,
        "passes_latest": passes_latest,
        "converged": _is_converged(ledger, latest_round),
        "undiscovered": undiscovered,
    }


def allowed_verdicts(facts: dict[str, Any]) -> dict[str, list[str]]:
    """Map each verdict to the reasons it is refused. An empty list means allowed."""
    hidden = facts["undiscovered"] is not None and facts["undiscovered"] >= 3
    refusals: dict[str, list[str]] = {"CONTINUE": [], "TARGETED": [], "DIMINISHING": [], "DONE": []}
    if not (facts["open_p0_p1"] > 0 or facts["gates_bad"] > 0 or hidden):
        refusals["CONTINUE"].append(
            "no open verified P0/P1 finding, no failing gate, and no meaningful estimate of 3 or more undiscovered defects"
        )
    if facts["open_p0_p2"] == 0:
        refusals["TARGETED"].append("no open verified P0 to P2 finding to target")
    if facts["open_p0_p1"] > 0 or facts["gates_bad"] > 0:
        refusals["DIMINISHING"].append("open verified P0/P1 findings or failing gates remain")
    for verdict in ("DIMINISHING", "DONE"):
        if not facts["gates_run"]:
            refusals[verdict].append("gates have not been run in the latest round")
        if facts["passes_latest"] < 2:
            refusals[verdict].append("fewer than 2 completed passes in the latest round")
    if facts["gates_bad"] > 0:
        refusals["DONE"].append("a gate failed, errored or timed out")
    if not facts["tests_passed"]:
        refusals["DONE"].append("the tests gate did not pass in the latest round")
    if facts["open_p0_p2"] > 0:
        refusals["DONE"].append("open verified P0 to P2 findings remain")
    if not facts["converged"]:
        refusals["DONE"].append("yield has not converged")
    return refusals


def suggest_verdict(facts: dict[str, Any]) -> str | None:
    """Pick the verdict the ledger supports best, or None when evidence is incomplete."""
    refusals = allowed_verdicts(facts)
    hidden = facts["undiscovered"] is not None and facts["undiscovered"] >= 3
    if not refusals["CONTINUE"] and (facts["open_p0_p2"] >= 4 or hidden or facts["passes_latest"] < 2):
        return "CONTINUE"
    if not refusals["TARGETED"]:
        return "TARGETED"
    if not refusals["CONTINUE"]:
        return "CONTINUE"
    if not refusals["DONE"] and facts["open_minor"] == 0:
        return "DONE"
    if not refusals["DIMINISHING"]:
        return "DIMINISHING"
    return None


def _sort_work_findings(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        items,
        key=lambda f: (
            SEVERITY_RANK.get(str(f.get("severity")), 9),
            COST_RANK.get(str(f.get("cost", "M")), 9),
            str(f.get("id", "")),
        ),
    )


def render_verdict(ledger: dict[str, Any], verdict: str, include: list[str] | None) -> str:
    """Render the Markdown verdict report template pre-filled with ledger evidence."""
    status = compute_status(ledger)
    latest_round = status["latest_round"]
    passes = sorted(
        [p for p in ledger.get("passes", []) if int(p.get("round", 0)) == latest_round],
        key=lambda p: str(p.get("pass", "")),
    )
    passes_desc = ", ".join(f"{p['pass']} ({p['method']})" for p in passes) if passes else "none"
    ind_str = "yes" if all(bool(p.get("independent", True)) for p in passes) and passes else ("no" if passes else "n/a")
    goal = ledger.get("goal") or "<none set>"

    gate_entry = _newest_gates_entry(ledger, latest_round) if latest_round > 0 else None
    gate_results = gate_entry.get("results", []) if gate_entry else []
    g_counts = status["latest_gates"] or {"pass": 0, "fail": 0, "skipped": 0, "error": 0, "timeout": 0}
    gates_line = f"{g_counts['pass']} pass, {g_counts['fail']} fail, {g_counts['skipped']} skipped"
    if g_counts["error"] or g_counts["timeout"]:
        gates_line += f", {g_counts['error']} error, {g_counts['timeout']} timeout"

    open_v = {sev: 0 for sev in ALLOWED_SEVERITIES}
    for item in ledger.get("findings", []):
        if item.get("status") in ("open", "reopened") and item.get("confidence") == "verified":
            sev = str(item.get("severity", "P3"))
            if sev in open_v:
                open_v[sev] += 1

    yield_str = ", ".join(
        str(y["new_verified"]["P0"] + y["new_verified"]["P1"] + y["new_verified"]["P2"])
        for y in status["yield_per_round"]
    ) or "0"

    est = estimate_round(ledger)
    if est.get("meaningful"):
        ci = est["ci95"]
        est_line = (
            f"- Estimate: {est['lincoln_petersen']} total (95% CI {ci[0]} to {ci[1]}), "
            f"about {est['undiscovered_estimate']} undiscovered"
        )
    else:
        est_line = f"- Estimate: not meaningful ({est.get('reason', 'unknown')})"
    if est.get("independent") is False:
        est_line += " Lower bound: passes were not independent."

    ch = status["changes_since_last_round"]
    since_line = (
        f"fixed {', '.join(ch['fixed']) or 'none'}. "
        f"wontfix {', '.join(ch['wontfix']) or 'none'}. "
        f"deferred {', '.join(ch['deferred']) or 'none'}. "
        f"reopened {', '.join(ch['reopened']) or 'none'}."
    )

    lines: list[str] = [f"# Repo triage verdict: {verdict}", ""]
    if verdict == "DONE":
        lines.extend(["This repo is in a good state; additional work would add little.", ""])
    lines.extend(
        [
            f"Round {latest_round}. Passes: {passes_desc}. Independent: {ind_str}.",
            f"Goal: {goal}",
            "",
            "## Evidence",
            f"- Gates: {gates_line}",
            f"- Open verified findings: P0 {open_v['P0']}, P1 {open_v['P1']}, P2 {open_v['P2']}, P3 {open_v['P3']}",
            f"- New verified P0 to P2 per round: {yield_str}",
            est_line,
            f"- Since last round: {since_line}",
            "",
        ]
    )

    open_findings = _sort_work_findings(
        [f for f in ledger.get("findings", []) if f.get("status") in ("open", "reopened")]
    )
    include_set = set(include) if include else None

    if verdict in ("CONTINUE", "TARGETED"):
        if include_set is not None and verdict == "TARGETED":
            doing = [f for f in open_findings if f.get("id") in include_set]
        else:
            doing = [
                f for f in open_findings if f.get("confidence") == "verified" and f.get("severity") in ("P0", "P1", "P2")
            ]
        doing_ids = {f.get("id") for f in doing}
        not_doing = [f for f in open_findings if f.get("id") not in doing_ids]

        heading = "## Work remaining (ordered by value over cost)" if verdict == "CONTINUE" else "## Doing (ordered by value over cost)"
        lines.extend([heading, "| ID | Sev | Cost | Title | Location |", "| :-- | :-- | :-- | :-- | :-- |"])
        for f in doing:
            lines.append(f"| {f['id']} | {f['severity']} | {f.get('cost', 'M')} | {f['title']} | {f['location']} |")
        lines.extend(["", "## Not doing, and why", "| ID | Sev | Title | Why not |", "| :-- | :-- | :-- | :-- |"])
        for f in not_doing:
            lines.append(f"| {f['id']} | {f['severity']} | {f['title']} | <FILL> |")
        lines.append("")
    elif verdict == "DIMINISHING":
        opt = open_findings[:5]
        lines.extend(["## Optional (short list)", "| ID | Sev | Cost | Title | Location |", "| :-- | :-- | :-- | :-- | :-- |"])
        for f in opt:
            lines.append(f"| {f['id']} | {f['severity']} | {f.get('cost', 'M')} | {f['title']} | {f['location']} |")
        lines.extend(["", "Recommendation: stop here unless you have a specific goal.", ""])
    elif verdict == "DONE":
        lines.append("## What was checked")
        for g in gate_results:
            reason_suffix = f" ({g['reason']})" if g.get("reason") else ""
            lines.append(f"- Gate {g['name']}: {g['status']}{reason_suffix}")
        for p in passes:
            lines.append(f"- Pass {p['pass']}: {p['method']}")
        lines.append("")

    lines.append("## Not checked")
    for g in gate_results:
        if g.get("status") == "skipped":
            lines.append(f"- {g['name']}: {g.get('reason') or 'skipped'}")
    lines.extend(
        [
            "- <FILL: areas no pass covered>",
            "",
            "## Confidence",
            "<FILL: high, medium or low, with one sentence of reasoning>",
            "",
            "## Cost against benefit",
            "<FILL: estimated tokens and hours for the Doing list, and what the user gets for it>",
        ]
    )
    return "\n".join(lines) + "\n"


