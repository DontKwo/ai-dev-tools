"""Evidence-based repository audit tool with ledger memory and verdict guards."""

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

if __package__ in (None, ""):
    _REPO_ROOT = Path(__file__).resolve().parent.parent
    if str(_REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT))

from scripts.paths import get_scripts_dir

ALLOWED_CATEGORIES = (
    "correctness",
    "security",
    "test-quality",
    "reliability-ux",
    "gui-ui",
    "maintainability",
    "performance",
    "docs-dx",
    "features",
)
ALLOWED_SEVERITIES = ("P0", "P1", "P2", "P3")
ALLOWED_CONFIDENCES = ("verified", "probable", "speculative")
ALLOWED_COSTS = ("S", "M", "L")
ALLOWED_STATUSES = ("open", "fixed", "wontfix", "deferred", "reopened")

SEVERITY_RANK: dict[str, int] = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
COST_RANK: dict[str, int] = {"S": 0, "M": 1, "L": 2}
DEFAULT_GATE_NAMES = ("tests", "lint", "typecheck", "doctor", "secrets", "deps", "build")
ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b")


class LedgerError(Exception):
    """Raised when an existing triage ledger cannot be parsed or has wrong schema."""


class ValidationError(Exception):
    """Raised when record inputs or CLI arguments fail validation."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _empty_ledger() -> dict[str, Any]:
    return {
        "schema": 1,
        "goal": "",
        "findings": [],
        "hunches": [],
        "passes": [],
        "gates": [],
    }


def _file_part(location: str) -> str:
    return re.sub(r":\d+(?::\d+)?$", "", location.strip()).replace("\\", "/").lower()


def fingerprint(category: str, location: str, title: str) -> str:
    """Stable id for one defect, independent of line numbers, slashes and letter case."""
    file_part = re.sub(r":\d+(?::\d+)?$", "", location.strip()).replace("\\", "/").lower()
    title_part = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
    return hashlib.sha256(f"{category}|{file_part}|{title_part}".encode("utf-8")).hexdigest()[:12]


def load_ledger(root: Path) -> dict[str, Any]:
    """Load `.triage/ledger.json` or return an empty schema-1 ledger if absent."""
    ledger_path = Path(root) / ".triage" / "ledger.json"
    if not ledger_path.exists():
        return _empty_ledger()
    try:
        raw = ledger_path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LedgerError(f"Ledger unreadable: {ledger_path}. It was not changed.") from exc
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise LedgerError(f"Ledger unreadable: {ledger_path}. It was not changed.")
    ledger = _empty_ledger()
    ledger["goal"] = str(data.get("goal", ""))
    for key in ("findings", "hunches", "passes", "gates"):
        field_val = data.get(key, [])
        if not isinstance(field_val, list):
            raise LedgerError(f"Ledger unreadable: {ledger_path}. It was not changed.")
        ledger[key] = field_val
    return ledger


def save_ledger(root: Path, ledger: dict[str, Any]) -> None:
    """Atomically persist `.triage/ledger.json` and ensure `.triage/.gitignore`."""
    triage_dir = Path(root) / ".triage"
    triage_dir.mkdir(parents=True, exist_ok=True)
    gitignore_path = triage_dir / ".gitignore"
    if not gitignore_path.exists():
        gitignore_path.write_text("tmp/\n", encoding="utf-8", newline="\n")
    ledger_path = triage_dir / "ledger.json"
    tmp_path = triage_dir / "ledger.json.tmp"
    payload = json.dumps(ledger, indent=2, ensure_ascii=False) + "\n"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(payload)
    os.replace(tmp_path, ledger_path)


def _next_id(items: list[dict[str, Any]], prefix: str) -> str:
    highest = 0
    pattern = re.compile(rf"^{re.escape(prefix)}-(\d+)$")
    for item in items:
        match = pattern.match(str(item.get("id", "")))
        if match:
            highest = max(highest, int(match.group(1)))
    return f"{prefix}-{highest + 1:04d}"


def _validate_pass_letter(pass_letter: str, allow_gate: bool = False) -> str:
    value = str(pass_letter or "").strip()
    if len(value) != 1 or not ("A" <= value <= "Z"):
        raise ValidationError("pass must be a single uppercase letter A-Z")
    if value == "G" and not allow_gate:
        raise ValidationError("pass 'G' is reserved for automated gate findings")
    return value


def _validate_round(round_no: Any) -> int:
    if not isinstance(round_no, int) or isinstance(round_no, bool) or round_no < 1:
        raise ValidationError("round must be an integer >= 1")
    return round_no


def record_finding(ledger: dict[str, Any], fields: dict[str, Any], now: str) -> dict[str, Any]:
    """Record a finding, hunch, status update, or pass completion on a ledger."""
    if fields.get("hunch"):
        text = str(fields["hunch"]).strip()
        if not text:
            raise ValidationError("hunch text cannot be empty")
        round_no = _validate_round(fields.get("round"))
        pass_letter = _validate_pass_letter(str(fields.get("pass", "")))
        hid = _next_id(ledger["hunches"], "H")
        ledger["hunches"].append({"id": hid, "text": text, "round": round_no, "pass": pass_letter})
        return {"id": hid, "action": "hunch", "status": "hunch", "possible_duplicates": []}

    if fields.get("pass_done"):
        round_no = _validate_round(fields.get("round"))
        pass_letter = _validate_pass_letter(str(fields.get("pass", "")))
        method = str(fields.get("method") or "").strip()
        if not method:
            raise ValidationError("--method is required with --pass-done")
        independent = bool(fields.get("independent", True))
        passes = [
            p
            for p in ledger["passes"]
            if not (p.get("round") == round_no and p.get("pass") == pass_letter)
        ]
        passes.append(
            {
                "round": round_no,
                "pass": pass_letter,
                "method": method,
                "independent": independent,
                "ts": now,
            }
        )
        ledger["passes"] = passes
        return {"id": f"R{round_no}-{pass_letter}", "action": "pass-done", "status": "closed", "possible_duplicates": []}

    if fields.get("id"):
        target_id = str(fields["id"]).strip()
        target = next((f for f in ledger["findings"] if f.get("id") == target_id), None)
        if target is None:
            raise ValidationError(f"unknown finding id: {target_id}")
        new_status = str(fields.get("status") or "").strip()
        if new_status not in ALLOWED_STATUSES:
            raise ValidationError(f"unknown status: {new_status}")
        cur_status = str(target.get("status", "open"))
        new_evidence = str(fields.get("new_evidence") or "").strip()
        if cur_status in ("wontfix", "deferred") and new_status in ("open", "reopened") and not new_evidence:
            raise ValidationError(f"cannot move {cur_status} finding {target_id} to {new_status} without --new-evidence")
        note = str(fields.get("note") or "").strip()
        if new_evidence and note:
            history_note = f"{note}; {new_evidence}"
        else:
            history_note = note or new_evidence or f"status set to {new_status}"
        target["status"] = new_status
        target.setdefault("history", []).append({"ts": now, "status": new_status, "note": history_note})
        return {"id": target_id, "action": "updated", "status": new_status, "possible_duplicates": []}

    title_raw = fields.get("title")
    if title_raw is None or not str(title_raw).strip():
        raise ValidationError("--title is required")
    title = re.sub(r"[\r\n]+", " ", str(title_raw)).strip()

    category = str(fields.get("category") or "").strip()
    if category not in ALLOWED_CATEGORIES:
        raise ValidationError(f"unknown category: {category}")

    severity = str(fields.get("severity") or "").strip()
    if severity not in ALLOWED_SEVERITIES:
        raise ValidationError(f"unknown severity: {severity}")

    confidence = str(fields.get("confidence") or "").strip()
    if confidence not in ALLOWED_CONFIDENCES:
        raise ValidationError(f"unknown confidence: {confidence}")

    cost = str(fields.get("cost") or "M").strip()
    if cost not in ALLOWED_COSTS:
        raise ValidationError(f"unknown cost: {cost}")

    evidence_raw = fields.get("evidence")
    if evidence_raw is None or len(str(evidence_raw).strip()) < 10:
        raise ValidationError("--evidence is required and must be at least 10 characters")
    evidence = str(evidence_raw).strip()

    location_raw = fields.get("location")
    if location_raw is None or not str(location_raw).strip():
        raise ValidationError("--location is required")
    location = str(location_raw).strip()

    round_no = _validate_round(fields.get("round"))
    pass_letter = _validate_pass_letter(str(fields.get("pass", "")), allow_gate=bool(fields.get("_allow_gate_pass")))

    fp = fingerprint(category, location, title)
    same_as = fields.get("same_as")
    existing: dict[str, Any] | None = None
    if same_as:
        same_as_str = str(same_as).strip()
        existing = next((f for f in ledger["findings"] if f.get("id") == same_as_str), None)
        if existing is None:
            raise ValidationError(f"unknown --same-as finding id: {same_as_str}")
    else:
        existing = next((f for f in ledger["findings"] if f.get("fingerprint") == fp), None)

    loc_file = _file_part(location)
    possible_dupes = [
        str(f["id"])
        for f in ledger["findings"]
        if f.get("category") == category
        and _file_part(str(f.get("location", ""))) == loc_file
        and (existing is None or f.get("id") != existing.get("id"))
    ]

    if existing is None:
        fid = _next_id(ledger["findings"], "F")
        finding = {
            "id": fid,
            "fingerprint": fp,
            "title": title,
            "category": category,
            "severity": severity,
            "confidence": confidence,
            "evidence": evidence,
            "location": location,
            "affected": str(fields.get("affected") or "").strip(),
            "cost": cost,
            "status": "open",
            "round": round_no,
            "pass": pass_letter,
            "seen": [{"round": round_no, "pass": pass_letter}],
            "history": [{"ts": now, "status": "open", "note": "created"}],
        }
        ledger["findings"].append(finding)
        return {"id": fid, "action": "created", "status": "open", "possible_duplicates": possible_dupes}

    seen = existing.setdefault("seen", [])
    seen_entry = {"round": round_no, "pass": pass_letter}
    if seen_entry not in seen:
        seen.append(seen_entry)

    new_evidence = str(fields.get("new_evidence") or "").strip()
    cur_status = str(existing.get("status", "open"))
    if new_evidence and cur_status in ("fixed", "wontfix", "deferred"):
        existing["status"] = "reopened"
        existing.setdefault("history", []).append({"ts": now, "status": "reopened", "note": new_evidence})
        if evidence and fields.get("_allow_gate_pass"):
            existing["evidence"] = evidence
        return {
            "id": str(existing["id"]),
            "action": "reopened",
            "status": "reopened",
            "possible_duplicates": possible_dupes,
        }

    if existing.get("round") == round_no:
        return {
            "id": str(existing["id"]),
            "action": "seen",
            "status": cur_status,
            "possible_duplicates": possible_dupes,
        }

    return {
        "id": str(existing["id"]),
        "action": "known",
        "status": cur_status,
        "possible_duplicates": possible_dupes,
    }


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


def _detect_repo_types(root: Path) -> list[str]:
    types: list[str] = []
    skip_dirs = {".git", ".venv", "venv", "node_modules", ".triage", "__pycache__"}
    is_python = any((root / name).is_file() for name in ("pyproject.toml", "setup.py", "requirements.txt"))
    if not is_python:
        for child in root.iterdir():
            if child.is_file() and child.suffix == ".py":
                is_python = True
                break
            if child.is_dir() and child.name not in skip_dirs:
                for grandchild in child.iterdir():
                    if grandchild.is_file() and grandchild.suffix == ".py":
                        is_python = True
                        break
                if is_python:
                    break
    if is_python:
        types.append("python")
    if (root / "package.json").is_file():
        types.append("node")
    if (root / "Cargo.toml").is_file():
        types.append("rust")
    return types


def _target_python(root: Path) -> str:
    for rel in (
        Path(".venv/Scripts/python.exe"),
        Path(".venv/bin/python"),
        Path("venv/Scripts/python.exe"),
        Path("venv/bin/python"),
    ):
        cand = root / rel
        if cand.is_file():
            return str(cand)
    return sys.executable


def _read_text_safe(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def _read_package_json(root: Path) -> dict[str, Any]:
    pkg = root / "package.json"
    if not pkg.is_file():
        return {}
    try:
        data = json.loads(pkg.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}


def detect_gates(root: Path, config: dict[str, Any]) -> list[dict[str, Any]]:
    """Detect objective verification gates and merge `.triage/gates.json` overrides."""
    root_path = Path(root)
    repo_types = _detect_repo_types(root_path)
    tpy = _target_python(root_path)
    spy = sys.executable
    scripts_dir = get_scripts_dir()
    pyproject_text = _read_text_safe(root_path / "pyproject.toml")
    pkg_json = _read_package_json(root_path)
    pkg_scripts = pkg_json.get("scripts", {}) if isinstance(pkg_json.get("scripts"), dict) else {}

    # 1. tests
    tests_cmd: list[str] | None = None
    tests_reason = "no test suite found"
    test_folder = "tests" if (root_path / "tests").is_dir() else ("test" if (root_path / "test").is_dir() else "")
    if "python" in repo_types and test_folder:
        if (root_path / "pytest.ini").is_file() or (root_path / "conftest.py").is_file() or "[tool.pytest" in pyproject_text:
            tests_cmd = [tpy, "-m", "pytest", "-q"]
        else:
            tests_cmd = [tpy, "-m", "unittest", "discover", "-s", test_folder, "-t", "."]
        tests_reason = ""
    elif "node" in repo_types and "test" in pkg_scripts and shutil.which("npm"):
        tests_cmd = ["npm", "test", "--silent"]
        tests_reason = ""
    elif "rust" in repo_types and shutil.which("cargo"):
        tests_cmd = ["cargo", "test", "--quiet"]
        tests_reason = ""

    # 2. lint
    lint_report = root_path / ".triage" / "tmp" / "lint_report.txt"
    lint_cmd = [spy, str(scripts_dir / "ai_linter.py"), ".", "--level", "strict", "--full", "--report", str(lint_report)]

    # 3. typecheck
    tc_cmd: list[str] | None = None
    tc_reason = "no type checker configured"
    if (root_path / "mypy.ini").is_file() or "[tool.mypy]" in pyproject_text:
        tc_cmd = [tpy, "-m", "mypy", "."]
        tc_reason = ""
    elif (root_path / "pyrightconfig.json").is_file() and shutil.which("pyright"):
        tc_cmd = ["pyright"]
        tc_reason = ""
    elif (root_path / "tsconfig.json").is_file() and shutil.which("npx"):
        tc_cmd = ["npx", "--no-install", "tsc", "--noEmit"]
        tc_reason = ""

    # 4. doctor
    doc_cmd = [spy, "scripts/doctor.py"] if (root_path / "scripts" / "doctor.py").is_file() else None
    doc_reason = "" if doc_cmd else "no scripts/doctor.py found"

    # 5. secrets
    secrets_cmd = [spy, str(scripts_dir / "secret_sanitizer.py"), "."]

    # 6. deps
    if "python" in repo_types:
        deps_cmd: list[str] | None = [spy, str(scripts_dir / "check_dependencies.py"), ".", "--strict"]
        deps_reason = ""
    else:
        deps_cmd = None
        deps_reason = "no offline dependency scanner for this repo type"

    # 7. build
    build_cmd: list[str] | None = None
    build_reason = "no build step found"
    if "python" in repo_types and "[build-system]" in pyproject_text and shutil.which("uv"):
        build_cmd = ["uv", "build", "--wheel", "--out-dir", str(root_path / ".triage" / "tmp" / "build")]
        build_reason = ""
    elif "node" in repo_types and "build" in pkg_scripts and shutil.which("npm"):
        build_cmd = ["npm", "run", "build", "--silent"]
        build_reason = ""
    elif "rust" in repo_types and shutil.which("cargo"):
        build_cmd = ["cargo", "build", "--quiet"]
        build_reason = ""

    specs: list[dict[str, Any]] = [
        {"name": "tests", "cmd": tests_cmd, "timeout": 900, "reason": tests_reason, "category": "correctness", "severity": "P1"},
        {"name": "lint", "cmd": lint_cmd, "timeout": 600, "reason": "", "category": "maintainability", "severity": "P2"},
        {"name": "typecheck", "cmd": tc_cmd, "timeout": 600, "reason": tc_reason, "category": "correctness", "severity": "P2"},
        {"name": "doctor", "cmd": doc_cmd, "timeout": 300, "reason": doc_reason, "category": "reliability-ux", "severity": "P2"},
        {"name": "secrets", "cmd": secrets_cmd, "timeout": 600, "reason": "", "category": "security", "severity": "P1"},
        {"name": "deps", "cmd": deps_cmd, "timeout": 300, "reason": deps_reason, "category": "correctness", "severity": "P1"},
        {"name": "build", "cmd": build_cmd, "timeout": 900, "reason": build_reason, "category": "correctness", "severity": "P1"},
    ]

    overrides = config.get("gates", {}) if isinstance(config.get("gates"), dict) else {}
    by_name = {s["name"]: s for s in specs}
    for name, ov in overrides.items():
        if not isinstance(ov, dict):
            continue
        if name in by_name:
            target = by_name[name]
        else:
            if "cmd" not in ov:
                continue
            target = {
                "name": str(name),
                "cmd": None,
                "timeout": 600,
                "reason": "",
                "category": "correctness",
                "severity": "P1",
            }
            specs.append(target)
            by_name[name] = target
        if "skip" in ov:
            target["cmd"] = None
            target["reason"] = str(ov["skip"])
        elif "cmd" in ov and isinstance(ov["cmd"], list):
            target["cmd"] = [str(part) for part in ov["cmd"]]
            target["reason"] = ""
        if "timeout" in ov:
            target["timeout"] = int(ov["timeout"])
    return specs


def _shorten_cmd(cmd: list[str], root: Path) -> str:
    scripts_dir = str(get_scripts_dir())
    scripts_name = get_scripts_dir().name
    root_str = str(root)
    root_name = root.name
    short: list[str] = []
    for idx, part in enumerate(cmd):
        if idx == 0 and (part == sys.executable or Path(part).name.lower().startswith("python")):
            short.append(Path(part).name)
        elif part == scripts_dir or part.startswith(scripts_dir + os.sep) or part.startswith(scripts_dir + "/"):
            short.append(scripts_name + part[len(scripts_dir) :])
        elif part == root_str or part.startswith(root_str + os.sep) or part.startswith(root_str + "/"):
            short.append(root_name + part[len(root_str) :])
        else:
            short.append(part)
    return " ".join(short)


def _format_tail(raw_text: str) -> str:
    cleaned = ANSI_RE.sub("", raw_text)
    lines = [ln for ln in cleaned.splitlines() if ln.strip()]
    tail = "\n".join(lines[-15:])
    if len(tail) > 1500:
        tail = tail[-1500:]
    return tail


def run_gate(spec: dict[str, Any], root: Path, timeout: int | None) -> dict[str, Any]:
    """Execute one gate specification and return a structured result dict without raising."""
    name = str(spec.get("name", ""))
    cmd = spec.get("cmd")
    if not cmd:
        return {
            "name": name,
            "status": "skipped",
            "exit_code": None,
            "seconds": 0.0,
            "cmd": "",
            "tail": "",
            "reason": str(spec.get("reason") or "skipped"),
        }

    cmd_list = [str(part) for part in cmd]
    cmd_display = _shorten_cmd(cmd_list, root)
    eff_timeout = timeout if timeout is not None else int(spec.get("timeout", 600))
    if name in ("lint", "build"):
        try:
            tmp_dir = root / ".triage" / "tmp"
            tmp_dir.mkdir(parents=True, exist_ok=True)
            gi = root / ".triage" / ".gitignore"
            if not gi.exists():
                gi.write_text("tmp/\n", encoding="utf-8", newline="\n")
        except OSError as exc:
            sys.stderr.write(f"warning: could not initialize .triage/tmp: {exc}\n")

    started = time.monotonic()
    try:
        proc = subprocess.run(
            cmd_list,
            cwd=str(root),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=eff_timeout,
        )
        elapsed = round(time.monotonic() - started, 2)
        out_bytes = (proc.stdout or b"") + (b"\n" if proc.stdout and proc.stderr else b"") + (proc.stderr or b"")
        decoded = out_bytes.decode("utf-8", errors="replace")
        status = "pass" if proc.returncode == 0 else "fail"
        return {
            "name": name,
            "status": status,
            "exit_code": proc.returncode,
            "seconds": elapsed,
            "cmd": cmd_display,
            "tail": _format_tail(decoded),
            "reason": "",
        }
    except subprocess.TimeoutExpired as exc:
        elapsed = round(time.monotonic() - started, 2)
        out_b = exc.stdout if isinstance(exc.stdout, bytes) else (exc.stdout or "").encode("utf-8", errors="replace")
        err_b = exc.stderr if isinstance(exc.stderr, bytes) else (exc.stderr or "").encode("utf-8", errors="replace")
        decoded = (out_b + b"\n" + err_b).decode("utf-8", errors="replace")
        return {
            "name": name,
            "status": "timeout",
            "exit_code": None,
            "seconds": elapsed,
            "cmd": cmd_display,
            "tail": _format_tail(decoded),
            "reason": f"timed out after {eff_timeout} s",
        }
    except (FileNotFoundError, PermissionError, OSError) as exc:
        elapsed = round(time.monotonic() - started, 2)
        return {
            "name": name,
            "status": "error",
            "exit_code": None,
            "seconds": elapsed,
            "cmd": cmd_display,
            "tail": "",
            "reason": str(exc),
        }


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


def _load_gates_config(root: Path, config_arg: str | None) -> dict[str, Any]:
    cfg_path = Path(config_arg) if config_arg else (root / ".triage" / "gates.json")
    if not config_arg and not cfg_path.exists():
        return {}
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValidationError(f"cannot read gates config {cfg_path}: {exc}") from exc


def _handle_cmd_gates(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    if args.record and args.round is None:
        sys.stderr.write("--round is required with --record\n")
        return 2
    config = _load_gates_config(root, args.config)
    specs = detect_gates(root, config)
    by_name = {s["name"]: s for s in specs}

    if args.only:
        requested = [item.strip() for item in args.only.split(",") if item.strip()]
        unknown = [name for name in requested if name not in by_name]
        if unknown:
            sys.stderr.write(f"Unknown gate(s): {', '.join(unknown)}\n")
            return 2
        selected = [by_name[name] for name in requested]
    else:
        selected = specs

    results = [run_gate(spec, root, args.timeout) for spec in selected]
    summary = {"pass": 0, "fail": 0, "skipped": 0, "error": 0, "timeout": 0}
    for res in results:
        summary[res["status"]] = summary.get(res["status"], 0) + 1
    ok = (summary["fail"] + summary["error"] + summary["timeout"]) == 0

    recorded_ids: list[str] = []
    round_out: int | None = None
    if args.record:
        round_no = _validate_round(args.round)
        round_out = round_no
        ledger = load_ledger(root)
        if args.goal is not None:
            ledger["goal"] = str(args.goal)
        now = _utc_now()
        ledger["gates"].append(
            {
                "round": round_no,
                "ts": now,
                "results": [
                    {
                        "name": r["name"],
                        "status": r["status"],
                        "exit_code": r["exit_code"],
                        "seconds": r["seconds"],
                        "reason": r["reason"],
                    }
                    for r in results
                ],
            }
        )
        for r in results:
            g_spec = by_name[r["name"]]
            loc = f"gate:{r['name']}"
            if r["status"] in ("fail", "error", "timeout"):
                ev_detail = f"{r['cmd']} -> {r['tail'] or r['reason'] or r['status']}"
                if len(ev_detail.strip()) < 10:
                    ev_detail = f"gate {r['name']} failed ({r['status']})"
                rec = record_finding(
                    ledger,
                    {
                        "title": f"Gate failed: {r['name']}",
                        "category": g_spec["category"],
                        "severity": g_spec["severity"],
                        "confidence": "verified",
                        "evidence": ev_detail,
                        "location": loc,
                        "round": round_no,
                        "pass": "G",
                        "new_evidence": ev_detail,
                        "_allow_gate_pass": True,
                    },
                    now,
                )
                recorded_ids.append(str(rec["id"]))
            elif r["status"] == "pass":
                for item in ledger["findings"]:
                    if item.get("location") == loc and item.get("status") in ("open", "reopened"):
                        record_finding(
                            ledger,
                            {
                                "id": item["id"],
                                "status": "fixed",
                                "note": f"gate passed in round {round_no}",
                            },
                            now,
                        )
        save_ledger(root, ledger)

    payload = {
        "schema": 1,
        "root": root.as_posix(),
        "repo_type": _detect_repo_types(root),
        "round": round_out,
        "gates": results,
        "summary": summary,
        "ok": ok,
        "recorded": recorded_ids,
    }
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return 0 if ok else 1


def _handle_cmd_record(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    ledger = load_ledger(root)
    fields: dict[str, Any] = {
        "title": args.title,
        "category": args.category,
        "severity": args.severity,
        "confidence": args.confidence,
        "evidence": args.evidence,
        "location": args.location,
        "round": args.round,
        "pass": args.pass_letter,
        "affected": args.affected,
        "cost": args.cost,
        "same_as": args.same_as,
        "new_evidence": args.new_evidence,
        "hunch": args.hunch,
        "id": args.id,
        "status": args.status,
        "note": args.note,
        "pass_done": args.pass_done,
        "method": args.method,
        "independent": args.independent != "no",
    }
    res = record_finding(ledger, fields, _utc_now())
    save_ledger(root, ledger)
    sys.stdout.write(json.dumps(res, ensure_ascii=False) + "\n")
    return 0


def _handle_cmd_status(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    ledger = load_ledger(root)
    st = compute_status(ledger, before_round=args.before_round)
    if args.as_json:
        sys.stdout.write(json.dumps(st, ensure_ascii=False) + "\n")
        return 0
    open_sev = st["open_by_severity"]
    by_stat = st["by_status"]
    lines = [
        f"Goal: {st['goal'] or '<none>'} | Latest round: {st['latest_round']} | Next round: {st['next_round']} | Converged: {st['converged']}",
        (
            f"Open by severity: P0={open_sev['P0']} P1={open_sev['P1']} P2={open_sev['P2']} P3={open_sev['P3']} "
            f"(open verified P0-P2: {st['open_verified_p0_p2']})"
        ),
        (
            f"Status totals: open={by_stat['open']} fixed={by_stat['fixed']} wontfix={by_stat['wontfix']} "
            f"deferred={by_stat['deferred']} reopened={by_stat['reopened']} | Hunches: {st['hunches']}"
        ),
    ]
    if st["latest_gates"]:
        lg = st["latest_gates"]
        lines.append(
            f"Latest gates (R{lg['round']}): {lg['pass']} pass, {lg['fail']} fail, {lg['skipped']} skipped, {lg['error']} error, {lg['timeout']} timeout"
        )
    for item in st["findings"][:25]:
        lines.append(
            f"{item['id']} {item['severity']} {item['confidence']} {item['status']} {item['category']} {item['location']} {item['title']}"
        )
    sys.stdout.write("\n".join(lines[:30]) + "\n")
    return 0


def _handle_cmd_estimate(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    ledger = load_ledger(root)
    pass_pair: tuple[str, str] | None = None
    if args.passes:
        parts = [p.strip() for p in args.passes.split(",") if p.strip()]
        if len(parts) != 2:
            raise ValidationError("--passes must contain exactly two comma-separated pass letters")
        pass_pair = (parts[0], parts[1])
    est = estimate_round(ledger, round_no=args.round, passes=pass_pair)
    if args.as_json:
        sys.stdout.write(json.dumps(est, ensure_ascii=False) + "\n")
        return 0
    if est["meaningful"]:
        p1, p2 = est["passes"]
        ci = est["ci95"]
        line = (
            f"Round {est['round']}, passes {p1} and {p2}: {est['n1']} and {est['n2']} verified findings, "
            f"{est['overlap']} shared. Estimated total {est['lincoln_petersen']} (95% CI {ci[0]} to {ci[1]}), "
            f"about {est['undiscovered_estimate']} undiscovered."
        )
        if est.get("note"):
            line += f" {est['note']}."
    else:
        line = f"Round {est['round']}: estimate not meaningful ({est['reason']})."
    sys.stdout.write(line + "\n")
    return 0


def _handle_cmd_verdict(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    ledger = load_ledger(root)
    facts = verdict_facts(ledger)
    refusals = allowed_verdicts(facts)
    suggestion = suggest_verdict(facts)

    chosen = args.verdict or suggestion
    include_ids = [i.strip() for i in args.include.split(",") if i.strip()] if args.include else None

    if args.verdict is None and chosen is None:
        all_reasons = list(dict.fromkeys(r for rs in refusals.values() for r in rs))
        if args.as_json:
            payload = {"schema": 1, "verdict": None, "suggested": None, "refusals": refusals, "facts": facts, "template": ""}
            sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
        else:
            sys.stderr.write("No verdict is supported yet: " + "; ".join(all_reasons) + "\n")
        return 3

    if args.verdict and refusals.get(args.verdict):
        reasons = refusals[args.verdict]
        if args.as_json:
            payload = {
                "schema": 1,
                "verdict": args.verdict,
                "suggested": suggestion,
                "refusals": refusals,
                "facts": facts,
                "template": "",
            }
            sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
        else:
            sys.stderr.write(f"Verdict {args.verdict} refused: " + "; ".join(reasons) + "\n")
            sys.stderr.write(f"Supported now: {suggestion or 'none'}\n")
        return 3

    assert chosen is not None
    template = render_verdict(ledger, chosen, include_ids)
    if args.as_json:
        payload = {
            "schema": 1,
            "verdict": chosen,
            "suggested": suggestion,
            "refusals": refusals,
            "facts": facts,
            "template": template,
        }
        sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(template)
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for repo triage."""
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", default=".", help="Target repository root (default: .)")

    parser = argparse.ArgumentParser(prog="repo-triage", description="Evidence-based repo audit and triage tool.")
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_gates = sub.add_parser("gates", parents=[common], help="Run objective repo gates")
    p_gates.add_argument("--only", help="Comma list of gate names")
    p_gates.add_argument("--timeout", type=int, help="Override timeout seconds for every gate")
    p_gates.add_argument("--config", help="Optional path to gates.json")
    p_gates.add_argument("--record", action="store_true", help="Record failing gates into .triage/ledger.json")
    p_gates.add_argument("--round", type=int, help="Round number (required with --record)")
    p_gates.add_argument("--goal", help="Set user goal in ledger")

    p_rec = sub.add_parser("record", parents=[common], help="Record finding, hunch, pass completion, or status update")
    p_rec.add_argument("--title")
    p_rec.add_argument("--category")
    p_rec.add_argument("--severity")
    p_rec.add_argument("--confidence")
    p_rec.add_argument("--evidence")
    p_rec.add_argument("--location")
    p_rec.add_argument("--round", type=int)
    p_rec.add_argument("--pass", dest="pass_letter")
    p_rec.add_argument("--affected")
    p_rec.add_argument("--cost")
    p_rec.add_argument("--same-as")
    p_rec.add_argument("--new-evidence")
    p_rec.add_argument("--hunch")
    p_rec.add_argument("--id")
    p_rec.add_argument("--status")
    p_rec.add_argument("--note")
    p_rec.add_argument("--pass-done", action="store_true")
    p_rec.add_argument("--method")
    p_rec.add_argument("--independent", choices=["yes", "no"], default="yes")

    p_st = sub.add_parser("status", parents=[common], help="Show ledger summary and open findings")
    p_st.add_argument("--json", dest="as_json", action="store_true")
    p_st.add_argument("--before-round", type=int)

    p_est = sub.add_parser("estimate", parents=[common], help="Capture-recapture estimate across passes")
    p_est.add_argument("--round", type=int)
    p_est.add_argument("--passes")
    p_est.add_argument("--json", dest="as_json", action="store_true")

    p_ver = sub.add_parser("verdict-template", parents=[common], help="Validate and render audit verdict template")
    p_ver.add_argument("--verdict", choices=["CONTINUE", "TARGETED", "DIMINISHING", "DONE"])
    p_ver.add_argument("--include")
    p_ver.add_argument("--json", dest="as_json", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point for `adt repo-triage` and `aitriage`."""
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    handlers = {
        "gates": _handle_cmd_gates,
        "record": _handle_cmd_record,
        "status": _handle_cmd_status,
        "estimate": _handle_cmd_estimate,
        "verdict-template": _handle_cmd_verdict,
    }
    try:
        return handlers[args.subcommand](args)
    except (LedgerError, ValidationError) as exc:
        sys.stderr.write(f"{exc}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
