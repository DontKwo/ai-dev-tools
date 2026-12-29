"""Triage ledger persistence, validation, and finding fingerprint model."""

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
    for attempt in range(5):
        try:
            os.replace(tmp_path, ledger_path)
            break
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.02 * (attempt + 1))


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


