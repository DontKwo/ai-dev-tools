"""Extended UI, triage, memory, context-mode, and 3D MCP tool handlers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from adt.context.token_compressor import compress_command_output as rtk_compress
from adt.mcp.handlers_core import error_text, require_str_arg
from adt.mcp.transport import CommandRunner, build_module_cmd


def _check_spelling(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    return [{"type": "text", "text": run_cmd([*build_module_cmd("adt.tools.spell_checker"), str(arguments.get("target") or ".")], effective_cwd, 120)}]


def _grill_user(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = build_module_cmd("adt.triage.grill_user")
    if arguments.get("async_mode"):
        cmd.append("--async")
    cmd.append(str(arguments.get("topic") or ""))
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _analyze_type_coverage(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    return [{"type": "text", "text": run_cmd([*build_module_cmd("adt.tools.type_coverage"), str(arguments.get("target") or ".")], effective_cwd, 120)}]


def _ui_lint(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    return [{"type": "text", "text": run_cmd([*build_module_cmd("adt.linter.ui_audit"), "audit", str(arguments.get("target") or ".")], effective_cwd, 120)}]


def _ui_evidence_summary(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    return [{"type": "text", "text": run_cmd([*build_module_cmd("adt.linter.ui_audit"), "evidence", str(arguments.get("target") or ".")], effective_cwd, 120)}]


def _manage_skills(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    action = str(arguments.get("action") or "status")
    cmd = [*build_module_cmd("adt.sync.skills_manager"), action]
    if action in ("enable", "disable"):
        skill_name, err = require_str_arg(arguments, "skill")
        if err or skill_name is None:
            return err or error_text("Missing skill name.")
        cmd.append(skill_name)
    if action == "status" and arguments.get("tools"):
        cmd.extend(["--tools", str(arguments["tools"])])
    if action in ("status", "sync"):
        if arguments.get("scope"):
            cmd.extend(["--scope", str(arguments["scope"])])
        ws_val = arguments.get("workspace") or (str(effective_cwd) if effective_cwd is not None else None)
        if ws_val:
            cmd.extend(["--workspace", str(ws_val)])
    if action == "sync":
        if arguments.get("tools"):
            cmd.extend(["--tools", str(arguments["tools"])])
        if arguments.get("dry_run"):
            cmd.append("--dry-run")
        if arguments.get("link"):
            cmd.append("--link")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _check_links(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = [*build_module_cmd("adt.tools.link_checker"), str(arguments.get("target") or ".")]
    if arguments.get("check_external"):
        cmd.append("--check-external")
    if arguments.get("verbose"):
        cmd.append("--verbose")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _compress_command_output(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    run_args = arguments.get("run_args")
    caveman = bool(arguments.get("caveman"))
    if run_args is not None:
        if not isinstance(run_args, list) or not run_args:
            return error_text("'run_args' must be a non-empty list of strings.")
        cmd = [*build_module_cmd("adt.context.token_compressor"), "--run"]
        if caveman:
            cmd.append("--caveman")
        cmd.append("--")
        cmd.extend([str(part) for part in run_args])
        return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]
    compressed, savings = rtk_compress(str(arguments.get("command", "")), str(arguments.get("raw_output", "")), caveman=caveman)
    return [{"type": "text", "text": f"[RTK-Filter: {savings * 100:.1f}% token savings]\n{compressed}"}]


def _ctx_execute(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    max_lines = str(arguments.get("max_lines", 80))
    code = arguments.get("code")
    if isinstance(code, str) and code.strip():
        lang = str(arguments.get("language") or "python")
        cmd = [*build_module_cmd("adt.context.context_mode"), "run", "--lang", lang, "--max-lines", max_lines, code]
        return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]
    raw_args = arguments.get("command_args")
    if not isinstance(raw_args, list) or not raw_args:
        return error_text("Provide 'command_args' or 'code' + 'language'.")
    cmd = [*build_module_cmd("adt.context.context_mode"), "exec", "--max-lines", max_lines, "--", *[str(p) for p in raw_args]]
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _ctx_search_index(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    query, err = require_str_arg(arguments, "query")
    if err or query is None:
        return err or error_text("Missing query.")
    target = str(arguments.get("target") or ".")
    limit = str(arguments.get("limit", 8))
    cmd = [*build_module_cmd("adt.context.context_mode"), "search", query, target, "--limit", limit]
    if arguments.get("reindex"):
        cmd.append("--reindex")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _ctx_session_summary(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    action = str(arguments.get("action") or "summary")
    target = str(arguments.get("target") or ".")
    if action == "record":
        cmd = [
            *build_module_cmd("adt.context.context_mode"),
            "record",
            str(arguments.get("event_type") or "note"),
            str(arguments.get("detail") or ""),
            "--target",
            target,
        ]
    else:
        cmd = [*build_module_cmd("adt.context.context_mode"), "summary", target]
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _analyze_blast_radius(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    target, err = require_str_arg(arguments, "target")
    if err or target is None:
        return err or error_text("Missing target.")
    cmd = [*build_module_cmd("adt.context.code_review_graph"), target]
    if arguments.get("multi_lang"):
        cmd.append("--multi-lang")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _extract_web_content(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    target, err = require_str_arg(arguments, "target")
    if err or target is None:
        return err or error_text("Missing target.")
    cmd = [*build_module_cmd("adt.tools.scrapling_tool"), target]
    if arguments.get("selector"):
        cmd.extend(["-s", str(arguments["selector"])])
    if arguments.get("format"):
        cmd.extend(["-f", str(arguments["format"])])
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _generate_diagram(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = [*build_module_cmd("adt.tools.diagram_generator"), str(arguments.get("type") or "flow")]
    if arguments.get("title"):
        cmd.extend(["--title", str(arguments["title"])])
    if arguments.get("data"):
        cmd.extend(["--data", str(arguments["data"])])
    if arguments.get("html"):
        cmd.append("--html")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _humanize_text(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    target, err = require_str_arg(arguments, "target")
    if err or target is None:
        return err or error_text("Missing target.")
    cmd = [*build_module_cmd("adt.tools.humanizer_tool"), target]
    if arguments.get("fix"):
        cmd.append("--fix")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _lookup_ui_ux_design(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    query, err = require_str_arg(arguments, "query")
    if err or query is None:
        return err or error_text("Missing query.")
    cmd = [*build_module_cmd("adt.tools.ui_ux_search")]
    if arguments.get("category"):
        cmd.extend(["-c", str(arguments["category"])])
    cmd.extend(["--", query])
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _manage_memory(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    action = str(arguments.get("action") or "summary")
    cmd = [*build_module_cmd("adt.context.memory_tool"), action]
    if action == "search":
        query, err = require_str_arg(arguments, "query")
        if err or query is None:
            return err or error_text("Missing 'query' for memory search.")
        cmd.append(query)
    elif action == "record":
        topic, err_t = require_str_arg(arguments, "topic")
        if err_t or topic is None:
            return err_t or error_text("Missing 'topic' for memory record.")
        note, err_n = require_str_arg(arguments, "note")
        if err_n or note is None:
            return err_n or error_text("Missing 'note' for memory record.")
        cmd.extend(["--topic", topic, "--note", note])
        if arguments.get("project"):
            cmd.extend(["--project", str(arguments["project"])])
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _manage_plan(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    action = str(arguments.get("action") or "status")
    cmd = [*build_module_cmd("adt.context.plan_tool"), action]
    if action in ("step", "mark", "append-note") and arguments.get("step_number") is not None:
        cmd.append(str(arguments["step_number"]))
    if action == "mark" and arguments.get("status"):
        cmd.append(str(arguments["status"]))
    elif action in ("section", "lines", "grep") and arguments.get("query"):
        cmd.append(str(arguments["query"]))
    elif action == "add-step" and arguments.get("topic"):
        cmd.append(str(arguments["topic"]))
    ws_val = arguments.get("workspace") or (str(effective_cwd) if effective_cwd is not None else None)
    if ws_val:
        cmd.extend(["--workspace", str(ws_val)])
    if arguments.get("name"):
        cmd.extend(["--name", str(arguments["name"])])
    if action == "init":
        if arguments.get("topic"):
            cmd.extend(["--topic", str(arguments["topic"])])
        if arguments.get("goal"):
            cmd.extend(["--goal", str(arguments["goal"])])
        if arguments.get("context_text"):
            cmd.extend(["--context-text", str(arguments["context_text"])])
        if arguments.get("steps") is not None:
            cmd.extend(["--steps-json", json.dumps(arguments["steps"])])
    if arguments.get("context"):
        cmd.append("--context")
    if arguments.get("above") is not None:
        cmd.extend(["--above", str(arguments["above"])])
    if arguments.get("below") is not None:
        cmd.extend(["--below", str(arguments["below"])])
    if arguments.get("note"):
        cmd.extend(["--note", str(arguments["note"])])
    if arguments.get("verify"):
        cmd.extend(["--verify", str(arguments["verify"])])
    if arguments.get("after") is not None:
        cmd.extend(["--after", str(arguments["after"])])
    if arguments.get("to_context"):
        cmd.append("--to-context")
    if arguments.get("force"):
        cmd.append("--force")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _run_deep_dive_survey(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = [*build_module_cmd("adt.triage.deep_dive"), str(arguments.get("target") or ".")]
    if arguments.get("topic"):
        cmd.extend(["--topic", str(arguments["topic"])])
    if arguments.get("scaffold"):
        cmd.append("--scaffold")
    if arguments.get("output"):
        cmd.extend(["--output", str(arguments["output"])])
    if arguments.get("json"):
        cmd.append("--json")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _continue_work(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = [*build_module_cmd("adt.triage.continue_work"), str(arguments.get("target") or ".")]
    if arguments.get("plan"):
        cmd.extend(["--plan", str(arguments["plan"])])
    if arguments.get("json"):
        cmd.append("--json")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _generate_3d_model(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    action = str(arguments.get("action") or "doctor")
    mod = build_module_cmd("adt.tools.model3d_tool")
    if action == "doctor":
        cmd = [*mod, "doctor", "--json"]
    elif action == "mcp_snippet":
        cmd = [*mod, "mcp-snippet"]
    elif action == "spec":
        cmd = [*mod, "spec", *(["--topic", str(arguments["topic"])] if arguments.get("topic") else [])]
    elif action == "inspect":
        mesh_path, err = require_str_arg(arguments, "input_file")
        if err or mesh_path is None:
            return err or error_text("Missing 'input_file' for inspect.")
        cmd = [*mod, "inspect", mesh_path]
    elif action == "html_viewer":
        cmd = [*mod, "html-viewer"]
        for arg_key, cli_flag in (("model_path", "--model"), ("title", "--title"), ("theme", "--theme"), ("out", "--output")):
            if arguments.get(arg_key):
                cmd.extend([cli_flag, str(arguments[arg_key])])
    elif action == "sculta":
        cmd = [*mod, "sculta"]
        if arguments.get("input_file"):
            cmd.append(str(arguments["input_file"]))
        elif arguments.get("script"):
            cmd.extend(["--script", str(arguments["script"])])
        else:
            return error_text("Provide 'script' or 'input_file' for action 'sculta'.")
        for arg_key, cli_flag in (("out", "--out"), ("render", "--render"), ("draw", "--draw"), ("unit", "--unit")):
            if arguments.get(arg_key):
                cmd.extend([cli_flag, str(arguments[arg_key])])
        if arguments.get("scene"):
            cmd.append("--scene")
    else:
        return error_text(f"Unknown generate_3d_model action '{action}'.")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _repo_triage_run_gates(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = [*build_module_cmd("adt.triage.repo_triage"), "gates", "--root", str(arguments.get("target") or ".")]
    if arguments.get("only"):
        cmd.extend(["--only", str(arguments["only"])])
    if arguments.get("goal") is not None:
        cmd.extend(["--goal", str(arguments["goal"])])
    if arguments.get("round") is not None:
        cmd.extend(["--record", "--round", str(arguments["round"])])
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 1800)}]


def _repo_triage_record(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = [*build_module_cmd("adt.triage.repo_triage"), "record", "--root", str(arguments.get("target") or ".")]
    flag_map = (
        ("title", "--title"), ("category", "--category"), ("severity", "--severity"),
        ("confidence", "--confidence"), ("evidence", "--evidence"), ("location", "--location"),
        ("affected", "--affected"), ("cost", "--cost"), ("pass", "--pass"),
        ("same_as", "--same-as"), ("new_evidence", "--new-evidence"), ("hunch", "--hunch"),
        ("id", "--id"), ("status", "--status"), ("note", "--note"), ("method", "--method"),
    )
    for key, flag in flag_map:
        if arguments.get(key) is not None:
            cmd.extend([flag, str(arguments[key])])
    if arguments.get("round") is not None:
        cmd.extend(["--round", str(arguments["round"])])
    if arguments.get("pass_done"):
        cmd.append("--pass-done")
    if arguments.get("independent") is not None:
        cmd.extend(["--independent", "yes" if arguments["independent"] else "no"])
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _parse_json_or_raw(text: str) -> Any:
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return text


def _repo_triage_verdict(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    target = str(arguments.get("target") or ".")
    mod = build_module_cmd("adt.triage.repo_triage")
    if arguments.get("before_round") is not None:
        cmd = [*mod, "status", "--root", target, "--json", "--before-round", str(arguments["before_round"])]
        return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]
    status_out = run_cmd([*mod, "status", "--root", target, "--json"], effective_cwd, 120)
    est_out = run_cmd([*mod, "estimate", "--root", target, "--json"], effective_cwd, 120)
    ver_cmd = [*mod, "verdict-template", "--root", target, "--json"]
    if arguments.get("verdict"):
        ver_cmd.extend(["--verdict", str(arguments["verdict"])])
    if arguments.get("include"):
        ver_cmd.extend(["--include", str(arguments["include"])])
    ver_out = run_cmd(ver_cmd, effective_cwd, 120)
    combined = {
        "status": _parse_json_or_raw(status_out),
        "estimate": _parse_json_or_raw(est_out),
        "verdict": _parse_json_or_raw(ver_out),
    }
    return [{"type": "text", "text": json.dumps(combined, ensure_ascii=False, separators=(",", ":"))}]


EXTENDED_HANDLERS = {
    "check_spelling": _check_spelling,
    "grill_user": _grill_user,
    "analyze_type_coverage": _analyze_type_coverage,
    "ui_lint": _ui_lint,
    "ui_evidence_summary": _ui_evidence_summary,
    "manage_skills": _manage_skills,
    "check_links": _check_links,
    "compress_command_output": _compress_command_output,
    "ctx_execute": _ctx_execute,
    "ctx_search_index": _ctx_search_index,
    "ctx_session_summary": _ctx_session_summary,
    "analyze_blast_radius": _analyze_blast_radius,
    "extract_web_content": _extract_web_content,
    "generate_diagram": _generate_diagram,
    "humanize_text": _humanize_text,
    "lookup_ui_ux_design": _lookup_ui_ux_design,
    "manage_memory": _manage_memory,
    "manage_plan": _manage_plan,
    "run_deep_dive_survey": _run_deep_dive_survey,
    "continue_work": _continue_work,
    "generate_3d_model": _generate_3d_model,
    "repo_triage_run_gates": _repo_triage_run_gates,
    "repo_triage_record": _repo_triage_record,
    "repo_triage_verdict": _repo_triage_verdict,
}
