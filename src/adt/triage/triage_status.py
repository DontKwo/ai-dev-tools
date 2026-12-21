"""Triage ledger round metrics, convergence check, and capture-recapture estimator."""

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

from adt.triage.triage_models import (
    ALLOWED_SEVERITIES,
    ALLOWED_STATUSES,
    SEVERITY_RANK,
    _file_part,
)

def _filter_ledger_before_round(ledger: dict[str, Any], before_round: int | None) -> dict[str, Any]:
    if before_round is None:
        return ledger
    findings: list[dict[str, Any]] = []
    for item in ledger.get("findings", []):
        if int(item.get("round", 0)) < before_round:
            copied = dict(item)
            copied["seen"] = [s for s in item.get("seen", []) if int(s.get("round", 0)) < before_round]
            findings.append(copied)
    return {
        "schema": ledger.get("schema", 1),
        "goal": ledger.get("goal", ""),
        "findings": findings,
        "hunches": [h for h in ledger.get("hunches", []) if int(h.get("round", 0)) < before_round],
        "passes": [p for p in ledger.get("passes", []) if int(p.get("round", 0)) < before_round],
        "gates": [g for g in ledger.get("gates", []) if int(g.get("round", 0)) < before_round],
    }


def _latest_round_in(ledger: dict[str, Any]) -> int:
    rounds: list[int] = []
    for key in ("findings", "passes", "gates"):
        for item in ledger.get(key, []):
            rounds.append(int(item.get("round", 0)))
    return max(rounds) if rounds else 0


def _newest_gates_entry(ledger: dict[str, Any], round_no: int) -> dict[str, Any] | None:
    entries = [g for g in ledger.get("gates", []) if int(g.get("round", 0)) == round_no]
    return entries[-1] if entries else None


def _is_converged(ledger: dict[str, Any], latest_round: int) -> bool:
    if latest_round == 0:
        return False
    passes_latest = len({p.get("pass") for p in ledger.get("passes", []) if int(p.get("round", 0)) == latest_round})
    if passes_latest < 2:
        return False
    for item in ledger.get("findings", []):
        if (
            int(item.get("round", 0)) == latest_round
            and item.get("confidence") == "verified"
            and item.get("severity") in ("P0", "P1", "P2")
        ):
            return False
    return True


def _changes_since_last_round(ledger: dict[str, Any], latest_round: int) -> dict[str, list[str]]:
    changes: dict[str, list[str]] = {"fixed": [], "wontfix": [], "deferred": [], "reopened": []}
    if latest_round < 2:
        return changes
    prev_round = latest_round - 1
    prev_timestamps: list[str] = []
    for key in ("gates", "passes"):
        for item in ledger.get(key, []):
            if int(item.get("round", 0)) == prev_round and item.get("ts"):
                prev_timestamps.append(str(item["ts"]))
    if not prev_timestamps:
        return changes
    cutoff = min(prev_timestamps)
    for item in sorted(ledger.get("findings", []), key=lambda f: str(f.get("id", ""))):
        fid = str(item.get("id", ""))
        history = item.get("history", [])
        for status_key in changes:
            ts_list = [str(h.get("ts", "")) for h in history if h.get("status") == status_key and h.get("ts")]
            if ts_list and max(ts_list) > cutoff:
                changes[status_key].append(fid)
    return changes


def compute_status(ledger: dict[str, Any], before_round: int | None = None) -> dict[str, Any]:
    """Compute summary statistics, per-round yield, and sorted findings."""
    scoped = _filter_ledger_before_round(ledger, before_round)
    latest_round = _latest_round_in(scoped)
    next_round = latest_round + 1

    by_status = {st: 0 for st in ALLOWED_STATUSES}
    open_by_sev = {sev: 0 for sev in ALLOWED_SEVERITIES}
    open_verified_p0_p2 = 0

    for item in scoped["findings"]:
        st = str(item.get("status", "open"))
        if st in by_status:
            by_status[st] += 1
        if st in ("open", "reopened"):
            sev = str(item.get("severity", "P3"))
            if sev in open_by_sev:
                open_by_sev[sev] += 1
            if item.get("confidence") == "verified" and sev in ("P0", "P1", "P2"):
                open_verified_p0_p2 += 1

    all_rounds = sorted(
        {
            int(item.get("round", 0))
            for key in ("findings", "passes", "gates")
            for item in scoped[key]
            if int(item.get("round", 0)) >= 1
        }
    )
    yield_per_round: list[dict[str, Any]] = []
    for rno in all_rounds:
        round_findings = [f for f in scoped["findings"] if int(f.get("round", 0)) == rno]
        new_verified = {sev: 0 for sev in ALLOWED_SEVERITIES}
        for item in round_findings:
            if item.get("confidence") == "verified":
                sev = str(item.get("severity", "P3"))
                if sev in new_verified:
                    new_verified[sev] += 1
        pass_letters = sorted({str(p.get("pass")) for p in scoped["passes"] if int(p.get("round", 0)) == rno})
        yield_per_round.append(
            {
                "round": rno,
                "new_total": len(round_findings),
                "new_verified": new_verified,
                "passes": pass_letters,
            }
        )

    latest_gates_summary: dict[str, Any] | None = None
    gate_entry = _newest_gates_entry(scoped, latest_round) if latest_round > 0 else None
    if gate_entry is not None:
        counts = {"pass": 0, "fail": 0, "skipped": 0, "error": 0, "timeout": 0}
        for res in gate_entry.get("results", []):
            gst = str(res.get("status", ""))
            if gst in counts:
                counts[gst] += 1
        latest_gates_summary = {"round": latest_round, **counts}

    sorted_findings = sorted(
        scoped["findings"],
        key=lambda f: (SEVERITY_RANK.get(str(f.get("severity")), 9), str(f.get("id", ""))),
    )
    compact_findings = [
        {
            "id": item.get("id"),
            "severity": item.get("severity"),
            "confidence": item.get("confidence"),
            "status": item.get("status"),
            "category": item.get("category"),
            "title": item.get("title"),
            "location": item.get("location"),
        }
        for item in sorted_findings
    ]

    return {
        "schema": 1,
        "goal": scoped.get("goal", ""),
        "latest_round": latest_round,
        "next_round": next_round,
        "by_status": by_status,
        "open_by_severity": open_by_sev,
        "open_verified_p0_p2": open_verified_p0_p2,
        "yield_per_round": yield_per_round,
        "converged": _is_converged(scoped, latest_round),
        "latest_gates": latest_gates_summary,
        "changes_since_last_round": _changes_since_last_round(scoped, latest_round),
        "hunches": len(scoped["hunches"]),
        "findings": compact_findings,
    }


def estimate_population(n1: int, n2: int, overlap: int) -> dict[str, Any]:
    """Lincoln-Petersen and Chapman estimates of total defects from two passes."""
    if min(n1, n2, overlap) < 0 or overlap > min(n1, n2):
        raise ValueError("overlap must be between 0 and the smaller pass count")
    union = n1 + n2 - overlap
    result: dict[str, Any] = {
        "n1": n1,
        "n2": n2,
        "overlap": overlap,
        "union": union,
        "meaningful": False,
        "reason": "",
        "lincoln_petersen": None,
        "chapman": None,
        "ci95": None,
        "undiscovered_estimate": None,
    }
    if n1 == 0 and n2 == 0:
        result["reason"] = "no verified findings in either pass"
        return result
    if overlap == 0:
        result["reason"] = "zero overlap: the passes found disjoint sets, so the total cannot be bounded"
        return result
    if min(n1, n2) < 3:
        result["reason"] = "tiny sample: fewer than 3 verified findings in a pass"
        return result
    lincoln = n1 * n2 / overlap
    chapman = (n1 + 1) * (n2 + 1) / (overlap + 1) - 1
    variance = (n1 + 1) * (n2 + 1) * (n1 - overlap) * (n2 - overlap) / ((overlap + 1) ** 2 * (overlap + 2))
    half_width = 1.96 * math.sqrt(variance)
    result["meaningful"] = True
    result["lincoln_petersen"] = round(lincoln, 2)
    result["chapman"] = round(chapman, 2)
    result["ci95"] = [round(max(float(union), chapman - half_width), 2), round(chapman + half_width, 2)]
    result["undiscovered_estimate"] = round(max(0.0, lincoln - union), 2)
    return result


def estimate_round(
    ledger: dict[str, Any],
    round_no: int | None = None,
    passes: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """Compute capture-recapture metrics for a ledger round across two completed passes."""
    passes_by_round: dict[int, dict[str, dict[str, Any]]] = {}
    for item in ledger.get("passes", []):
        rno = int(item.get("round", 0))
        pletter = str(item.get("pass", ""))
        if rno >= 1 and pletter and pletter != "G":
            passes_by_round.setdefault(rno, {})[pletter] = item

    target_round = round_no
    if target_round is None:
        two_pass_rounds = [r for r, pmap in passes_by_round.items() if len(pmap) >= 2]
        if two_pass_rounds:
            target_round = max(two_pass_rounds)
        else:
            target_round = _latest_round_in(ledger)

    closed_map = passes_by_round.get(target_round or 0, {})
    closed_letters = sorted(closed_map.keys())
    if len(closed_letters) < 2:
        out = estimate_population(0, 0, 0)
        out["reason"] = "fewer than 2 completed passes"
        independent = all(bool(closed_map[k].get("independent", True)) for k in closed_letters)
        note = "" if independent else "passes were not independent; overlap is inflated and the estimate is a lower bound"
        return {"schema": 1, "round": target_round, "passes": closed_letters, "independent": independent, "note": note, **out}

    if passes is not None:
        p1, p2 = passes
    else:
        p1, p2 = closed_letters[0], closed_letters[1]

    s1 = {
        str(f["id"])
        for f in ledger.get("findings", [])
        if f.get("confidence") == "verified"
        and any(s.get("round") == target_round and s.get("pass") == p1 for s in f.get("seen", []))
    }
    s2 = {
        str(f["id"])
        for f in ledger.get("findings", [])
        if f.get("confidence") == "verified"
        and any(s.get("round") == target_round and s.get("pass") == p2 for s in f.get("seen", []))
    }
    stats = estimate_population(len(s1), len(s2), len(s1 & s2))
    ind1 = bool(closed_map.get(p1, {}).get("independent", True))
    ind2 = bool(closed_map.get(p2, {}).get("independent", True))
    independent = ind1 and ind2
    note = "" if independent else "passes were not independent; overlap is inflated and the estimate is a lower bound"
    return {
        "schema": 1,
        "round": target_round,
        "passes": [p1, p2],
        "independent": independent,
        "note": note,
        **stats,
    }


