"""Evidence-based repository audit CLI (`adt repo-triage`)."""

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
    ALLOWED_CATEGORIES, ALLOWED_CONFIDENCES, ALLOWED_COSTS, ALLOWED_SEVERITIES, ALLOWED_STATUSES,
    ANSI_RE, COST_RANK, DEFAULT_GATE_NAMES, SEVERITY_RANK, LedgerError, ValidationError,
    _empty_ledger, _file_part, _next_id, _utc_now, _validate_pass_letter, _validate_round,
    fingerprint, load_ledger, record_finding, save_ledger,
)
from adt.triage.triage_status import (
    _changes_since_last_round, _filter_ledger_before_round, _is_converged, _latest_round_in,
    _newest_gates_entry, compute_status, estimate_population, estimate_round,
)
from adt.triage.triage_gates import (
    _detect_repo_types, _format_tail, _read_package_json, _read_text_safe,
    _shorten_cmd, _target_python, detect_gates, run_gate,
)
from adt.triage.triage_verdict import (
    _sort_work_findings, allowed_verdicts, render_verdict, suggest_verdict, verdict_facts,
)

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
