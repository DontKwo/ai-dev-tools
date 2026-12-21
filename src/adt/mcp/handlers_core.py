"""Core MCP tool handler implementations."""

from __future__ import annotations

import re
import time
from pathlib import Path

from adt.mcp.transport import CommandRunner, build_module_cmd, truncate_output
from adt.paths import get_report_dir
from adt.tools_config import resolve_linter_profile


def error_text(msg: str) -> list[dict]:
    return [{"type": "text", "text": f"Error: {msg}"}]


def require_str_arg(arguments: dict, key: str) -> tuple[str | None, list[dict] | None]:
    raw_val = arguments.get(key)
    if not isinstance(raw_val, str) or not raw_val.strip():
        return None, error_text(f"Missing or invalid string parameter '{key}'.")
    return raw_val, None


def _run_linter(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = [*build_module_cmd("adt.linter.engine"), target]
    if arguments.get("diff_only"):
        cmd.append("--diff")
    if arguments.get("full_scan"):
        cmd.append("--full")
    profile_name = arguments.get("profile")
    if profile_name in ("safe", "standard", "strict", "full"):
        prof = resolve_linter_profile(str(profile_name))
        if not arguments.get("level"):
            cmd.extend(["--level", str(prof.get("level", "strict"))])
        skips = [str(c) for c in prof.get("skip", []) if str(c).isdigit()]
        if skips:
            cmd.extend(["--skip", ",".join(skips)])
    if arguments.get("level") in ("safe", "standard", "strict", "full"):
        cmd.extend(["--level", str(arguments["level"])])
    if arguments.get("no_cache"):
        cmd.append("--no-cache")
    started_at = time.time()
    output = run_cmd(cmd, effective_cwd, 120)
    target_path = Path(target)
    project_root = target_path.resolve() if target_path.is_absolute() else (Path.cwd() / target_path).resolve()
    safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", project_root.name) or "project"
    report_file = get_report_dir() / f"lint_report_{safe_name}.txt"
    if report_file.exists():
        try:
            if report_file.stat().st_mtime >= started_at - 1.0:
                report_content = report_file.read_text(encoding="utf-8", errors="replace")
                output = truncate_output(f"{output}\n\n--- LINT REPORT ---\n{report_content}")
        except OSError:
            return [{"type": "text", "text": output}]
    return [{"type": "text", "text": output}]


def _run_safe_fixer(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = [*build_module_cmd("adt.linter.fixer"), str(arguments.get("target") or ".")]
    if arguments.get("dry_run", False):
        cmd.append("--dry-run")
    if arguments.get("fix_emojis", False):
        cmd.append("--fix-emojis")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _get_symbol_map(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = [*build_module_cmd("adt.context.repo_map"), str(arguments.get("target") or "."), "--max-lines", str(arguments.get("max_lines", 300))]
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _clean_mojibake(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = [*build_module_cmd("adt.tools.clean_encoding"), str(arguments.get("target") or ".")]
    if arguments.get("dry_run", False):
        cmd.append("--dry-run")
    if arguments.get("degrees_to_word", False):
        cmd.append("--degrees-to-word")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _check_environment_health(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = build_module_cmd("adt.cli.doctor")
    if arguments.get("heal", False):
        cmd.append("--heal")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _prune_dead_code(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = [*build_module_cmd("adt.tools.prune_dead_code"), str(arguments.get("target") or ".")]
    if arguments.get("fix", False):
        cmd.append("--fix")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _boost_type_annotations(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = [*build_module_cmd("adt.tools.boost_types"), str(arguments.get("target") or ".")]
    if arguments.get("fix", False):
        cmd.append("--fix")
    if arguments.get("fallback_any", False):
        cmd.append("--fallback-any")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _scan_hallucinated_dependencies(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = [*build_module_cmd("adt.tools.check_dependencies"), str(arguments.get("target") or ".")]
    if arguments.get("strict", False):
        cmd.append("--strict")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _convert_to_markdown(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    target, err = require_str_arg(arguments, "target")
    if err or target is None:
        return err or error_text("Missing target.")
    cmd = [*build_module_cmd("adt.tools.to_markdown"), target]
    if arguments.get("max_pages") is not None:
        cmd.extend(["--max-pages", str(arguments["max_pages"])])
    if arguments.get("max_lines") is not None:
        cmd.extend(["--max-lines", str(arguments["max_lines"])])
    if arguments.get("meta"):
        cmd.append("--meta")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _get_codebase_tree(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = [*build_module_cmd("adt.context.dir_overview"), str(arguments.get("target") or ".")]
    if arguments.get("depth") is not None:
        cmd.extend(["--depth", str(arguments["depth"])])
    if arguments.get("ext"):
        cmd.extend(["--ext", str(arguments["ext"])])
    if arguments.get("stats"):
        cmd.append("--stats")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _search_codebase(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    query, err = require_str_arg(arguments, "query")
    if err or query is None:
        return err or error_text("Missing query.")
    cmd = build_module_cmd("adt.context.fast_search")
    if arguments.get("regex"):
        cmd.append("--regex")
    if arguments.get("context") is not None:
        cmd.extend(["--context", str(arguments["context"])])
    if arguments.get("ext"):
        cmd.extend(["--ext", str(arguments["ext"])])
    if arguments.get("max_results") is not None:
        cmd.extend(["--max-results", str(arguments["max_results"])])
    if arguments.get("ignore_case"):
        cmd.append("--ignore-case")
    cmd.extend(["--", query, str(arguments.get("target") or ".")])
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _slice_file_lines(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    target, err = require_str_arg(arguments, "target")
    if err or target is None:
        return err or error_text("Missing target.")
    cmd = build_module_cmd("adt.context.slice_file")
    if arguments.get("head") is not None:
        cmd.extend(["--head", str(arguments["head"])])
    if arguments.get("tail") is not None:
        cmd.extend(["--tail", str(arguments["tail"])])
    cmd.extend(["--", target])
    if arguments.get("range"):
        cmd.append(str(arguments["range"]))
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _redact_git_diff(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = build_module_cmd("adt.context.redact_diff")
    if arguments.get("staged"):
        cmd.append("--staged")
    if arguments.get("commit"):
        cmd.extend(["--commit", str(arguments["commit"])])
    if arguments.get("max_lines") is not None:
        cmd.extend(["--max-lines", str(arguments["max_lines"])])
    if arguments.get("stat"):
        cmd.append("--stat")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _manage_checkpoints(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    action, err = require_str_arg(arguments, "action")
    if err or action is None:
        return err or error_text("Missing action.")
    cmd = [*build_module_cmd("adt.cli.rollback"), action]
    if arguments.get("name"):
        cmd.append(str(arguments["name"]))
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _sync_rules(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = build_module_cmd("adt.sync.sync_rules")
    if arguments.get("source"):
        cmd.extend(["--source", str(arguments["source"])])
    if arguments.get("dry_run"):
        cmd.append("--dry-run")
    if effective_cwd is not None:
        cmd.extend(["--workspace", str(effective_cwd)])
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _smart_test_runner(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = build_module_cmd("adt.tools.smart_test_runner")
    if arguments.get("all"):
        cmd.append("--all")
    if arguments.get("runner"):
        cmd.extend(["--runner", str(arguments["runner"])])
    if isinstance(arguments.get("files"), list):
        cmd.extend([str(item) for item in arguments["files"]])
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _analyze_token_budget(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = [*build_module_cmd("adt.context.token_budget"), str(arguments.get("target") or ".")]
    if arguments.get("threshold") is not None:
        cmd.extend(["--threshold", str(arguments["threshold"])])
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _pack_context_bundle(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = build_module_cmd("adt.context.pack_context")
    if arguments.get("diff"):
        cmd.append("--diff")
    if arguments.get("staged"):
        cmd.append("--staged")
    if arguments.get("symbols"):
        cmd.append("--symbols")
    if isinstance(arguments.get("files"), list):
        cmd.extend([str(item) for item in arguments["files"]])
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _scan_secrets(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = [*build_module_cmd("adt.tools.secret_sanitizer"), str(arguments.get("target") or ".")]
    if arguments.get("mask"):
        cmd.append("--mask")
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _install_completion_hooks(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = build_module_cmd("adt.sync.install_antigravity_hooks")
    if arguments.get("scope"):
        cmd.extend(["--scope", str(arguments["scope"])])
    if arguments.get("event"):
        cmd.extend(["--event", str(arguments["event"])])
    if arguments.get("remove"):
        cmd.append("--remove")
    if effective_cwd is not None:
        cmd.extend(["--workspace", str(effective_cwd)])
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


def _audit_variable_names(arguments: dict, effective_cwd: Path | None, run_cmd: CommandRunner) -> list[dict]:
    cmd = [*build_module_cmd("adt.tools.check_variable_names"), str(arguments.get("target") or ".")]
    return [{"type": "text", "text": run_cmd(cmd, effective_cwd, 120)}]


CORE_HANDLERS = {
    "run_linter": _run_linter,
    "run_safe_fixer": _run_safe_fixer,
    "get_symbol_map": _get_symbol_map,
    "clean_mojibake": _clean_mojibake,
    "check_environment_health": _check_environment_health,
    "prune_dead_code": _prune_dead_code,
    "boost_type_annotations": _boost_type_annotations,
    "scan_hallucinated_dependencies": _scan_hallucinated_dependencies,
    "convert_to_markdown": _convert_to_markdown,
    "get_codebase_tree": _get_codebase_tree,
    "search_codebase": _search_codebase,
    "slice_file_lines": _slice_file_lines,
    "redact_git_diff": _redact_git_diff,
    "manage_checkpoints": _manage_checkpoints,
    "sync_rules": _sync_rules,
    "smart_test_runner": _smart_test_runner,
    "analyze_token_budget": _analyze_token_budget,
    "pack_context_bundle": _pack_context_bundle,
    "scan_secrets": _scan_secrets,
    "install_completion_hooks": _install_completion_hooks,
    "audit_variable_names": _audit_variable_names,
}
