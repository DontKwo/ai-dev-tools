#!/usr/bin/env python3
"""Standard Model Context Protocol (MCP) Server for Developer's AI Tools.
Exposes the 115-rule linter, safe auto-fixer, token reducers, and encoding cleaner
directly as native MCP tools to Claude, Cursor, Windsurf, Cline, and Antigravity.
"""

import argparse
import json
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    _pkg_parent = str(Path(__file__).resolve().parent.parent)
    if _pkg_parent not in sys.path:
        sys.path.insert(0, _pkg_parent)

from scripts import __version__  # noqa: 12
from scripts.paths import get_package_root, get_scripts_dir, is_repo_checkout  # noqa: 12
from scripts.token_compressor import compress_command_output as rtk_compress  # noqa: 12
from scripts.tools_config import resolve_linter_profile  # noqa: 12

REPO_ROOT = get_package_root()
SCRIPTS_DIR = get_scripts_dir()
LINTER_SCRIPT = SCRIPTS_DIR / "ai_linter.py"
FIXER_SCRIPT = SCRIPTS_DIR / "lint_fixer.py"
REPO_MAP_SCRIPT = SCRIPTS_DIR / "repo_map.py"
ENCODING_SCRIPT = SCRIPTS_DIR / "clean_encoding.py"
DOCTOR_SCRIPT = SCRIPTS_DIR / "doctor.py"
PRUNE_SCRIPT = SCRIPTS_DIR / "prune_dead_code.py"
BOOST_SCRIPT = SCRIPTS_DIR / "boost_types.py"
DEPS_SCRIPT = SCRIPTS_DIR / "check_dependencies.py"
MARKDOWN_SCRIPT = SCRIPTS_DIR / "to_markdown.py"
TREE_SCRIPT = SCRIPTS_DIR / "dir_overview.py"
SEARCH_SCRIPT = SCRIPTS_DIR / "fast_search.py"
SLICE_SCRIPT = SCRIPTS_DIR / "slice_file.py"
DIFF_SCRIPT = SCRIPTS_DIR / "redact_diff.py"
ROLLBACK_SCRIPT = SCRIPTS_DIR / "rollback.py"
SYNC_SCRIPT = SCRIPTS_DIR / "sync_rules.py"
TEST_RUNNER_SCRIPT = SCRIPTS_DIR / "smart_test_runner.py"
TOKEN_BUDGET_SCRIPT = SCRIPTS_DIR / "token_budget.py"
PACK_CONTEXT_SCRIPT = SCRIPTS_DIR / "pack_context.py"
SECRET_SCRIPT = SCRIPTS_DIR / "secret_sanitizer.py"
HOOK_SCRIPT = SCRIPTS_DIR / "install_antigravity_hooks.py"
VARS_SCRIPT = SCRIPTS_DIR / "check_variable_names.py"
SPELL_SCRIPT = SCRIPTS_DIR / "spell_checker.py"
GRILL_SCRIPT = SCRIPTS_DIR / "grill_user.py"
TYPE_COVERAGE_SCRIPT = SCRIPTS_DIR / "type_coverage.py"
AIUI_SCRIPT = SCRIPTS_DIR / "aiui.py"
SKILLS_SCRIPT = SCRIPTS_DIR / "skills_manager.py"
LINK_CHECKER_SCRIPT = SCRIPTS_DIR / "link_checker.py"
TOKEN_COMPRESSOR_SCRIPT = SCRIPTS_DIR / "token_compressor.py"
CONTEXT_MODE_SCRIPT = SCRIPTS_DIR / "context_mode.py"
CODE_REVIEW_GRAPH_SCRIPT = SCRIPTS_DIR / "code_review_graph.py"
SCRAPLING_SCRIPT = SCRIPTS_DIR / "scrapling_tool.py"
DIAGRAM_SCRIPT = SCRIPTS_DIR / "diagram_generator.py"
MODEL3D_SCRIPT = SCRIPTS_DIR / "model3d_tool.py"
HUMANIZER_SCRIPT = SCRIPTS_DIR / "humanizer_tool.py"
MEMORY_SCRIPT = SCRIPTS_DIR / "memory_tool.py"
UI_UX_SEARCH_SCRIPT = SCRIPTS_DIR / "ui_ux_search.py"
DEEP_DIVE_SCRIPT = SCRIPTS_DIR / "deep_dive.py"
CONTINUE_SCRIPT = SCRIPTS_DIR / "continue_work.py"
REPO_TRIAGE_SCRIPT = SCRIPTS_DIR / "repo_triage.py"

IS_WINDOWS = platform.system() == "Windows"
BASE_CMD: list[str] = (
    ["uv", "run", "--no-project", "python"]
    if is_repo_checkout() and shutil.which("uv")
    else [sys.executable or ("python" if IS_WINDOWS else "python3")]
)


MAX_TOOL_OUTPUT_CHARS = 100_000


def _is_mocked_io() -> bool:
    return (
        "Mock" in type(sys.stdin.readline).__name__
        or "Mock" in type(sys.stdout.write).__name__
        or not hasattr(sys.stdin, "buffer")
        or not hasattr(sys.stdout, "buffer")
    )


def send_response(response: dict, use_ndjson: bool = False) -> None:
    body = json.dumps(response, ensure_ascii=False)
    if _is_mocked_io():
        if use_ndjson:
            sys.stdout.write(body + "\n")
        else:
            sys.stdout.write(f"Content-Length: {len(body.encode('utf-8'))}\r\n\r\n{body}")
        sys.stdout.flush()
        return
    body_bytes = body.encode("utf-8")
    if use_ndjson:
        sys.stdout.buffer.write(body_bytes + b"\n")
    else:
        header = f"Content-Length: {len(body_bytes)}\r\n\r\n".encode("ascii")
        sys.stdout.buffer.write(header + body_bytes)
    sys.stdout.buffer.flush()


def _truncate_output(output: str) -> str:
    if len(output) <= MAX_TOOL_OUTPUT_CHARS:
        return output
    head = output[:50_000]
    tail = output[-45_000:]
    omitted = len(output) - len(head) - len(tail)
    return f"{head}\n\n... [truncated {omitted} chars] ...\n\n{tail}"


def run_command_tool(cmd: list[str], cwd: Path | None = None, timeout: int = 120) -> str:
    work_dir = cwd or (REPO_ROOT if is_repo_checkout() else Path.cwd())
    if cwd is not None and not Path(cwd).is_dir():
        return f"Error executing tool: Working directory does not exist: {cwd}"
    try:
        res = subprocess.run(
            cmd,
            cwd=str(work_dir),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        output = res.stdout
        if res.stderr:
            output += ("\n" if output else "") + res.stderr
        return _truncate_output(output or "Executed successfully with no output.")
    except subprocess.TimeoutExpired:
        return f"Error executing tool: Command timed out after {timeout}s."
    except Exception as e:
        return f"Error executing tool: {e}"


def resolve_cwd(arguments: dict, target_key: str = "target") -> Path | None:
    if not isinstance(arguments, dict):
        return None
    raw_cwd = arguments.get("cwd")
    if isinstance(raw_cwd, str) and raw_cwd.strip():
        return Path(raw_cwd).expanduser().resolve()
    target = arguments.get(target_key)
    if isinstance(target, str) and target.strip() and "://" not in target:
        tp = Path(target)
        if tp.is_dir():
            return tp.resolve()
        if tp.is_file():
            return tp.parent.resolve()
    return None


TOOLS = [
    {
        "name": "run_linter",
        "description": "Run 115-rule polyglot AST, UI, repo, and style linter.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Path (default: .)"},
                "diff_only": {"type": "boolean", "description": "Git changed files only"},
                "full_scan": {"type": "boolean", "description": "Scan entire tree"},
                "level": {"type": "string", "enum": ["safe", "standard", "strict", "full"], "description": "Strictness (default: strict)"},
                "profile": {"type": "string", "enum": ["safe", "standard", "strict", "full"], "description": "Preset profile"},
                "no_cache": {"type": "boolean", "description": "Bypass cache"},
            },
        },
    },
    {
        "name": "run_safe_fixer",
        "description": "Apply safe mechanical fixes (null checks, quotes, nbsp). Skips em dashes.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Path"},
                "dry_run": {"type": "boolean", "description": "Preview only"},
                "fix_emojis": {"type": "boolean", "description": "Strip emojis"},
            },
            "required": ["target"],
        },
    },
    {
        "name": "get_symbol_map",
        "description": "Compact AST map of classes, methods, and functions.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Root path"},
                "max_lines": {"type": "integer", "description": "Line cap (default: 300)"},
            },
        },
    },
    {
        "name": "clean_mojibake",
        "description": "Repair corrupted UTF-8/Windows-1252 mojibake.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "File or dir"},
                "dry_run": {"type": "boolean", "description": "Preview only"},
                "degrees_to_word": {"type": "boolean", "description": "Replace degree sign with 'degrees'"},
            },
        },
    },
    {
        "name": "check_environment_health",
        "description": "Audit AI tool configs, Python runtime, and paths.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "heal": {"type": "boolean", "description": "Auto-heal stale paths"},
                "cwd": {"type": "string", "description": "Working directory"},
            },
        },
    },
    {
        "name": "prune_dead_code",
        "description": "Detect unused imports and dead symbols via AST.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Path"},
                "fix": {"type": "boolean", "description": "Remove unused imports in-place"},
            },
        },
    },
    {
        "name": "boost_type_annotations",
        "description": "Infer and apply Python parameter/return type annotations (Rule 11).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Path"},
                "fix": {"type": "boolean", "description": "Write in-place"},
                "fallback_any": {"type": "boolean", "description": "Use Any for unknowns"},
            },
        },
    },
    {
        "name": "scan_hallucinated_dependencies",
        "description": "Detect hallucinated, undeclared, or unused Python imports.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Path"},
                "strict": {"type": "boolean", "description": "Fail on undeclared deps"},
            },
        },
    },
    {
        "name": "convert_to_markdown",
        "description": "Convert PDF, DOCX, PPTX, XLSX, CSV, IPYNB, or HTML to Markdown.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "File path"},
                "max_pages": {"type": "integer", "description": "Page/slide cap"},
                "max_lines": {"type": "integer", "description": "Line cap"},
                "meta": {"type": "boolean", "description": "Prepend metadata header"},
            },
            "required": ["target"],
        },
    },
    {
        "name": "get_codebase_tree",
        "description": "Directory hierarchy with optional sizes and line counts.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Root dir"},
                "depth": {"type": "integer", "description": "Max depth (default: 3)"},
                "ext": {"type": "string", "description": "Extensions CSV (e.g. py,ts)"},
                "stats": {"type": "boolean", "description": "Include sizes/lines"},
            },
        },
    },
    {
        "name": "search_codebase",
        "description": "Fast regex/literal search with context and result caps.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query"},
                "target": {"type": "string", "description": "Path"},
                "regex": {"type": "boolean", "description": "Regex mode"},
                "context": {"type": "integer", "description": "Context lines (default: 1)"},
                "ext": {"type": "string", "description": "Extensions CSV"},
                "max_results": {"type": "integer", "description": "Max matches (default: 30)"},
                "ignore_case": {"type": "boolean", "description": "Case-insensitive"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "slice_file_lines",
        "description": "Read exact line range, head, or tail with line numbers.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "File path"},
                "range": {"type": "string", "description": "Range (e.g. 50-100)"},
                "head": {"type": "integer", "description": "First N lines"},
                "tail": {"type": "integer", "description": "Last N lines"},
            },
            "required": ["target"],
        },
    },
    {
        "name": "redact_git_diff",
        "description": "Compress git diff around changed symbols.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "staged": {"type": "boolean", "description": "Staged changes"},
                "commit": {"type": "string", "description": "Base ref"},
                "max_lines": {"type": "integer", "description": "Line cap (default: 300)"},
                "stat": {"type": "boolean", "description": "Show savings stats"},
                "cwd": {"type": "string", "description": "Working directory"},
            },
        },
    },
    {
        "name": "manage_checkpoints",
        "description": "Save, diff, list, clear, or restore workspace checkpoints.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["save", "restore", "diff", "list", "clear"],
                    "description": "Action",
                },
                "name": {"type": "string", "description": "Checkpoint name"},
                "cwd": {"type": "string", "description": "Working directory"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "sync_rules",
        "description": "Sync rule files across installed AI editors.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source": {"type": "string", "description": "Template path"},
                "dry_run": {"type": "boolean", "description": "Preview only"},
                "cwd": {"type": "string", "description": "Working directory"},
            },
        },
    },
    {
        "name": "smart_test_runner",
        "description": "Run unit tests impacted by changed files via AST graph.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "files": {"type": "array", "items": {"type": "string"}, "description": "Files or tests"},
                "all": {"type": "boolean", "description": "Run full suite"},
                "runner": {"type": "string", "enum": ["unittest", "pytest"], "description": "Test runner"},
                "cwd": {"type": "string", "description": "Working directory"},
            },
        },
    },
    {
        "name": "analyze_token_budget",
        "description": "Estimate token usage across files and directories.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Path (default: .)"},
                "threshold": {"type": "integer", "description": "Flag threshold (default: 5000)"},
            },
        },
    },
    {
        "name": "pack_context_bundle",
        "description": "Bundle files, diffs, and symbol maps into compact payloads.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "files": {"type": "array", "items": {"type": "string"}, "description": "Files"},
                "diff": {"type": "boolean", "description": "Include diff"},
                "staged": {"type": "boolean", "description": "Include staged diff"},
                "symbols": {"type": "boolean", "description": "Include symbol map"},
                "cwd": {"type": "string", "description": "Working directory"},
            },
        },
    },
    {
        "name": "scan_secrets",
        "description": "Scan and mask API keys, tokens, and credentials.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Path"},
                "mask": {"type": "boolean", "description": "Mask output"},
            },
        },
    },
    {
        "name": "install_completion_hooks",
        "description": "Install or remove Antigravity task-completion lint hooks.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scope": {"type": "string", "enum": ["workspace", "global", "both"], "description": "Scope"},
                "event": {"type": "string", "enum": ["PostInvocation", "Stop"], "description": "Event"},
                "remove": {"type": "boolean", "description": "Remove hook"},
                "cwd": {"type": "string", "description": "Working directory"},
            },
        },
    },
    {
        "name": "audit_variable_names",
        "description": "Audit Python files for vague or single-letter identifiers.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Path (default: .)"},
            },
        },
    },
    {
        "name": "check_spelling",
        "description": "Check identifiers, comments, and docs for typos.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Path (default: .)"},
            },
        },
    },
    {
        "name": "grill_user",
        "description": "Stress-test a plan or design via frontier questioning.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "Topic or plan"},
                "async_mode": {"type": "boolean", "description": "Output non-blocking defaults"},
                "cwd": {"type": "string", "description": "Working directory"},
            },
        },
    },
    {
        "name": "analyze_type_coverage",
        "description": "Report parameter and return type annotation coverage.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Path (default: .)"},
            },
        },
    },
    {
        "name": "ui_lint",
        "description": "Run multi-framework UI quality, a11y, and evidence audit.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Path (default: .)"},
            },
        },
    },
    {
        "name": "ui_evidence_summary",
        "description": "Summarize ui_evidence.json logs and layout findings.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Root (default: .)"},
            },
        },
    },
    {
        "name": "manage_skills",
        "description": "List, inspect, toggle, or sync editor skills.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["list", "status", "enable", "disable", "sync"],
                    "description": "Action (default: status)",
                },
                "skill": {"type": "string", "description": "Skill name"},
                "tools": {"type": "string", "description": "Editors CSV (for status/sync)"},
                "scope": {"type": "string", "enum": ["workspace", "global", "both"], "description": "Scope"},
                "workspace": {"type": "string", "description": "Target workspace"},
                "dry_run": {"type": "boolean", "description": "Preview only"},
                "link": {"type": "boolean", "description": "Symlink skills on sync"},
                "cwd": {"type": "string", "description": "Working directory"},
            },
        },
    },
    {
        "name": "check_links",
        "description": "Audit markdown links, anchors, and release targets.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Path (default: .)"},
                "check_external": {"type": "boolean", "description": "Check HTTP URLs"},
                "verbose": {"type": "boolean", "description": "Verbose output"},
            },
        },
    },
    {
        "name": "compress_command_output",
        "description": "Run or filter command output through RTK token compressor.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "Command label"},
                "raw_output": {"type": "string", "description": "Captured text"},
                "run_args": {"type": "array", "items": {"type": "string"}, "description": "Command argv"},
                "caveman": {"type": "boolean", "description": "Ultra-terse output"},
                "cwd": {"type": "string", "description": "Working dir"},
            },
        },
    },
    {
        "name": "ctx_execute",
        "description": "Run command in Context Mode and cap summary lines.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "command_args": {"type": "array", "items": {"type": "string"}, "description": "Command argv"},
                "max_lines": {"type": "integer", "description": "Line cap (default: 80)"},
                "cwd": {"type": "string", "description": "Working dir"},
            },
            "required": ["command_args"],
        },
    },
    {
        "name": "ctx_search_index",
        "description": "Query workspace SQLite FTS5 index with BM25 snippets.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Query"},
                "target": {"type": "string", "description": "Root (default: .)"},
                "limit": {"type": "integer", "description": "Max hits (default: 8)"},
                "reindex": {"type": "boolean", "description": "Force re-index"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "ctx_session_summary",
        "description": "Record or read Context Mode session continuity events.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["summary", "record"], "description": "Action (default: summary)"},
                "event_type": {"type": "string", "description": "Category"},
                "detail": {"type": "string", "description": "Summary"},
                "target": {"type": "string", "description": "Root"},
            },
        },
    },
    {
        "name": "analyze_blast_radius",
        "description": "Compute transitive dependents, impacted tests, and risk.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "File or repo path"},
                "multi_lang": {"type": "boolean", "description": "Include polyglot files"},
                "cwd": {"type": "string", "description": "Working dir"},
            },
            "required": ["target"],
        },
    },
    {
        "name": "extract_web_content",
        "description": "Extract markdown, text, or tables from URLs/HTML via Scrapling.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "URL or HTML path"},
                "selector": {"type": "string", "description": "CSS selector"},
                "format": {"type": "string", "enum": ["markdown", "text", "html"], "description": "Format"},
            },
            "required": ["target"],
        },
    },
    {
        "name": "generate_diagram",
        "description": "Generate standalone SVG/HTML flow, sequence, quadrant, timeline, or arch diagrams.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "type": {"type": "string", "enum": ["flow", "sequence", "quadrant", "timeline", "architecture"], "description": "Diagram type"},
                "title": {"type": "string", "description": "Title"},
                "data": {"type": "string", "description": "JSON data"},
                "html": {"type": "boolean", "description": "Wrap in HTML"},
                "cwd": {"type": "string", "description": "Working directory"},
            },
            "required": ["type"],
        },
    },
    {
        "name": "humanize_text",
        "description": "Audit and clean AI writing patterns from text/markdown.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "File path"},
                "fix": {"type": "boolean", "description": "Fix in-place"},
            },
            "required": ["target"],
        },
    },
    {
        "name": "lookup_ui_ux_design",
        "description": "Query UI/UX rules, visual styles, color tokens, and Impeccable verbs.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Keywords or verb"},
                "category": {"type": "string", "enum": ["styles", "colors", "typography", "ux", "impeccable", "all"], "description": "Catalog"},
                "cwd": {"type": "string", "description": "Working directory"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "manage_memory",
        "description": "Search, summarize, or record persistent memory notes.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["search", "summary", "record"], "description": "Action"},
                "query": {"type": "string", "description": "Search query (for search)"},
                "topic": {"type": "string", "description": "Topic (for record)"},
                "note": {"type": "string", "description": "Note (for record)"},
                "project": {"type": "string", "description": "Project"},
                "cwd": {"type": "string", "description": "Working directory"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "run_deep_dive_survey",
        "description": "Survey codebase structure, gaps, and UI stacks to scaffold design doc.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Path (default: .)"},
                "topic": {"type": "string", "description": "Topic"},
                "scaffold": {"type": "boolean", "description": "Include design sections"},
                "output": {"type": "string", "description": "Output path"},
                "json": {"type": "boolean", "description": "JSON output"},
            },
        },
    },
    {
        "name": "continue_work",
        "description": "Inspect dirty files, lint reports, and checkpoints to resume interrupted tasks.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Root (default: .)"},
                "plan": {"type": "string", "description": "Original plan"},
                "json": {"type": "boolean", "description": "JSON output"},
            },
        },
    },
    {
        "name": "generate_3d_model",
        "description": "Generate STL/OBJ/STEP/3MF/GLB models via Sculta or standalone Three.js HTML viewers.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["sculta", "html_viewer", "doctor", "inspect", "spec", "mcp_snippet"], "description": "Action"},
                "script": {"type": "string", "description": "Inline Sculta-Pipe script"},
                "input_file": {"type": "string", "description": "Path to .sculta file or mesh"},
                "out": {"type": "string", "description": "Output 3D path (.stl, .obj, .step, .3mf, .glb, .html)"},
                "render": {"type": "string", "description": "Studio PNG preview path"},
                "draw": {"type": "string", "description": "Dimensioned SVG blueprint path"},
                "unit": {"type": "string", "description": "Unit (mm, cm, m, in)"},
                "scene": {"type": "boolean", "description": "Export multi-part scene"},
                "model_path": {"type": "string", "description": "Model path for HTML viewer (.glb, .stl, .obj)"},
                "title": {"type": "string", "description": "Viewer page title"},
                "theme": {"type": "string", "enum": ["dark", "light"], "description": "Viewer theme"},
                "topic": {"type": "string", "description": "Sculta spec topic"},
                "cwd": {"type": "string", "description": "Working directory"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "repo_triage_run_gates",
        "description": "Run objective repo gates; compact pass/fail JSON.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string"},
                "only": {"type": "string"},
                "round": {"type": "integer"},
                "goal": {"type": "string"},
            },
        },
    },
    {
        "name": "repo_triage_record",
        "description": "Append one evidence-backed finding to .triage/ledger.json.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string"},
                "title": {"type": "string"},
                "category": {
                    "type": "string",
                    "enum": [
                        "correctness",
                        "security",
                        "test-quality",
                        "reliability-ux",
                        "gui-ui",
                        "maintainability",
                        "performance",
                        "docs-dx",
                        "features",
                    ],
                },
                "severity": {"type": "string", "enum": ["P0", "P1", "P2", "P3"]},
                "confidence": {"type": "string", "enum": ["verified", "probable", "speculative"]},
                "evidence": {"type": "string"},
                "location": {"type": "string"},
                "affected": {"type": "string"},
                "cost": {"type": "string", "enum": ["S", "M", "L"]},
                "round": {"type": "integer"},
                "pass": {"type": "string"},
                "same_as": {"type": "string"},
                "new_evidence": {"type": "string"},
                "hunch": {"type": "string"},
                "id": {"type": "string"},
                "status": {"type": "string", "enum": ["open", "fixed", "wontfix", "deferred", "reopened"]},
                "note": {"type": "string"},
                "pass_done": {"type": "boolean"},
                "method": {"type": "string"},
                "independent": {"type": "boolean"},
            },
        },
    },
    {
        "name": "repo_triage_verdict",
        "description": "Ledger status, capture-recapture estimate, and verdict template.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string"},
                "verdict": {"type": "string", "enum": ["CONTINUE", "TARGETED", "DIMINISHING", "DONE"]},
                "include": {"type": "string"},
                "before_round": {"type": "integer"},
            },
        },
    },
]


def _error_text(msg: str) -> list[dict]:
    return [{"type": "text", "text": f"Error: {msg}"}]


def _require_str_arg(arguments: dict, key: str) -> tuple[str | None, list[dict] | None]:
    raw_val = arguments.get(key)
    if not isinstance(raw_val, str) or not raw_val.strip():
        return None, _error_text(f"Missing or invalid string parameter '{key}'.")
    return raw_val, None


def _handle_run_linter(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(LINTER_SCRIPT), target]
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
    output = run_command_tool(cmd, cwd=effective_cwd)
    base_dir = effective_cwd or (REPO_ROOT if is_repo_checkout() else Path.cwd())
    target_path = Path(target)
    project_root = target_path.resolve() if target_path.is_absolute() else (base_dir / target_path).resolve()
    safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", project_root.name) or "project"
    report_dir = SCRIPTS_DIR if is_repo_checkout() else (Path(tempfile.gettempdir()) / "ai-dev-tools-reports")
    report_file = report_dir / f"lint_report_{safe_name}.txt"
    if report_file.exists():
        try:
            if report_file.stat().st_mtime >= started_at - 1.0:
                report_content = report_file.read_text(encoding="utf-8", errors="replace")
                output = _truncate_output(f"{output}\n\n--- LINT REPORT ---\n{report_content}")
        except OSError:
            return [{"type": "text", "text": output}]
    return [{"type": "text", "text": output}]


def _handle_run_safe_fixer(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(FIXER_SCRIPT), target]
    if arguments.get("dry_run", False):
        cmd.append("--dry-run")
    if arguments.get("fix_emojis", False):
        cmd.append("--fix-emojis")
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_get_symbol_map(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    max_lines = str(arguments.get("max_lines", 300))
    cmd = BASE_CMD + [str(REPO_MAP_SCRIPT), target, "--max-lines", max_lines]
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_clean_mojibake(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(ENCODING_SCRIPT), target]
    if arguments.get("dry_run", False):
        cmd.append("--dry-run")
    if arguments.get("degrees_to_word", False):
        cmd.append("--degrees-to-word")
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_check_environment_health(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    cmd = BASE_CMD + [str(DOCTOR_SCRIPT)]
    if arguments.get("heal", False):
        cmd.append("--heal")
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_prune_dead_code(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(PRUNE_SCRIPT), target]
    if arguments.get("fix", False):
        cmd.append("--fix")
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_boost_type_annotations(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(BOOST_SCRIPT), target]
    if arguments.get("fix", False):
        cmd.append("--fix")
    if arguments.get("fallback_any", False):
        cmd.append("--fallback-any")
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_scan_hallucinated_dependencies(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(DEPS_SCRIPT), target]
    if arguments.get("strict", False):
        cmd.append("--strict")
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_convert_to_markdown(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target, err = _require_str_arg(arguments, "target")
    if err or target is None:
        return err or _error_text("Missing target.")
    cmd = BASE_CMD + [str(MARKDOWN_SCRIPT), target]
    if "max_pages" in arguments and arguments["max_pages"] is not None:
        cmd.extend(["--max-pages", str(arguments["max_pages"])])
    if "max_lines" in arguments and arguments["max_lines"] is not None:
        cmd.extend(["--max-lines", str(arguments["max_lines"])])
    if arguments.get("meta"):
        cmd.append("--meta")
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_get_codebase_tree(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(TREE_SCRIPT), target]
    if "depth" in arguments and arguments["depth"] is not None:
        cmd.extend(["--depth", str(arguments["depth"])])
    if "ext" in arguments and arguments["ext"]:
        cmd.extend(["--ext", str(arguments["ext"])])
    if arguments.get("stats"):
        cmd.append("--stats")
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_search_codebase(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    query, err = _require_str_arg(arguments, "query")
    if err or query is None:
        return err or _error_text("Missing query.")
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(SEARCH_SCRIPT)]
    if arguments.get("regex"):
        cmd.append("--regex")
    if "context" in arguments and arguments["context"] is not None:
        cmd.extend(["--context", str(arguments["context"])])
    if "ext" in arguments and arguments["ext"]:
        cmd.extend(["--ext", str(arguments["ext"])])
    if "max_results" in arguments and arguments["max_results"] is not None:
        cmd.extend(["--max-results", str(arguments["max_results"])])
    if arguments.get("ignore_case"):
        cmd.append("--ignore-case")
    cmd.extend(["--", query, target])
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_slice_file_lines(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target, err = _require_str_arg(arguments, "target")
    if err or target is None:
        return err or _error_text("Missing target.")
    cmd = BASE_CMD + [str(SLICE_SCRIPT)]
    if "head" in arguments and arguments["head"] is not None:
        cmd.extend(["--head", str(arguments["head"])])
    if "tail" in arguments and arguments["tail"] is not None:
        cmd.extend(["--tail", str(arguments["tail"])])
    cmd.extend(["--", target])
    if "range" in arguments and arguments["range"]:
        cmd.append(str(arguments["range"]))
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_redact_git_diff(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    cmd = BASE_CMD + [str(DIFF_SCRIPT)]
    if arguments.get("staged"):
        cmd.append("--staged")
    if "commit" in arguments and arguments["commit"]:
        cmd.extend(["--commit", str(arguments["commit"])])
    if "max_lines" in arguments and arguments["max_lines"] is not None:
        cmd.extend(["--max-lines", str(arguments["max_lines"])])
    if arguments.get("stat"):
        cmd.append("--stat")
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_manage_checkpoints(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    action, err = _require_str_arg(arguments, "action")
    if err or action is None:
        return err or _error_text("Missing action.")
    cmd = BASE_CMD + [str(ROLLBACK_SCRIPT), action]
    if "name" in arguments and arguments["name"]:
        cmd.append(str(arguments["name"]))
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_sync_rules(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    cmd = BASE_CMD + [str(SYNC_SCRIPT)]
    if "source" in arguments and arguments["source"]:
        cmd.extend(["--source", str(arguments["source"])])
    if arguments.get("dry_run"):
        cmd.append("--dry-run")
    if effective_cwd is not None:
        cmd.extend(["--workspace", str(effective_cwd)])
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_smart_test_runner(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    cmd = BASE_CMD + [str(TEST_RUNNER_SCRIPT)]
    if arguments.get("all"):
        cmd.append("--all")
    if "runner" in arguments and arguments["runner"]:
        cmd.extend(["--runner", str(arguments["runner"])])
    if "files" in arguments and isinstance(arguments["files"], list):
        cmd.extend([str(f) for f in arguments["files"]])
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_analyze_token_budget(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(TOKEN_BUDGET_SCRIPT), target]
    if "threshold" in arguments and arguments["threshold"] is not None:
        cmd.extend(["--threshold", str(arguments["threshold"])])
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_pack_context_bundle(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    cmd = BASE_CMD + [str(PACK_CONTEXT_SCRIPT)]
    if arguments.get("diff"):
        cmd.append("--diff")
    if arguments.get("staged"):
        cmd.append("--staged")
    if arguments.get("symbols"):
        cmd.append("--symbols")
    if "files" in arguments and isinstance(arguments["files"], list):
        cmd.extend([str(f) for f in arguments["files"]])
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_scan_secrets(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(SECRET_SCRIPT), target]
    if arguments.get("mask"):
        cmd.append("--mask")
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_install_completion_hooks(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    cmd = BASE_CMD + [str(HOOK_SCRIPT)]
    if "scope" in arguments and arguments["scope"]:
        cmd.extend(["--scope", str(arguments["scope"])])
    if "event" in arguments and arguments["event"]:
        cmd.extend(["--event", str(arguments["event"])])
    if arguments.get("remove"):
        cmd.append("--remove")
    if effective_cwd is not None:
        cmd.extend(["--workspace", str(effective_cwd)])
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_audit_variable_names(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(VARS_SCRIPT), target]
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_check_spelling(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(SPELL_SCRIPT), target]
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_grill_user(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    topic = str(arguments.get("topic") or "")
    cmd = BASE_CMD + [str(GRILL_SCRIPT)]
    if arguments.get("async_mode"):
        cmd.append("--async")
    cmd.append(topic)
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_analyze_type_coverage(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(TYPE_COVERAGE_SCRIPT), target]
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_ui_lint(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(AIUI_SCRIPT), "audit", target]
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_ui_evidence_summary(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(AIUI_SCRIPT), "evidence", target]
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_manage_skills(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    action = str(arguments.get("action") or "status")
    cmd = BASE_CMD + [str(SKILLS_SCRIPT), action]
    if action in ("enable", "disable"):
        skill_name, err = _require_str_arg(arguments, "skill")
        if err or skill_name is None:
            return err or _error_text("Missing skill name.")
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
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_check_links(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(LINK_CHECKER_SCRIPT), target]
    if arguments.get("check_external"):
        cmd.append("--check-external")
    if arguments.get("verbose"):
        cmd.append("--verbose")
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_compress_command_output(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    run_args = arguments.get("run_args")
    caveman = bool(arguments.get("caveman"))
    if run_args is not None:
        if not isinstance(run_args, list) or not run_args:
            return _error_text("'run_args' must be a non-empty list of strings.")
        cmd = BASE_CMD + [str(TOKEN_COMPRESSOR_SCRIPT), "--run"]
        if caveman:
            cmd.append("--caveman")
        cmd.append("--")
        cmd.extend([str(part) for part in run_args])
        output = run_command_tool(cmd, cwd=effective_cwd)
        return [{"type": "text", "text": output}]
    compressed, savings = rtk_compress(
        str(arguments.get("command", "")),
        str(arguments.get("raw_output", "")),
        caveman=caveman,
    )
    return [{"type": "text", "text": f"[RTK-Filter: {savings * 100:.1f}% token savings]\n{compressed}"}]


def _handle_ctx_execute(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    raw_args = arguments.get("command_args")
    if not isinstance(raw_args, list) or not raw_args:
        return _error_text("'command_args' must be a non-empty list of command arguments.")
    command_args = [str(part) for part in raw_args]
    max_lines = str(arguments.get("max_lines", 80))
    cmd = BASE_CMD + [str(CONTEXT_MODE_SCRIPT), "exec", "--max-lines", max_lines, "--"] + command_args
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_ctx_search_index(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    query, err = _require_str_arg(arguments, "query")
    if err or query is None:
        return err or _error_text("Missing query.")
    target = str(arguments.get("target") or ".")
    limit = str(arguments.get("limit", 8))
    cmd = BASE_CMD + [str(CONTEXT_MODE_SCRIPT), "search", query, target, "--limit", limit]
    if arguments.get("reindex"):
        cmd.append("--reindex")
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_ctx_session_summary(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    action = str(arguments.get("action") or "summary")
    target = str(arguments.get("target") or ".")
    if action == "record":
        ev_type = str(arguments.get("event_type") or "note")
        detail = str(arguments.get("detail") or "")
        cmd = BASE_CMD + [str(CONTEXT_MODE_SCRIPT), "record", ev_type, detail, "--target", target]
    else:
        cmd = BASE_CMD + [str(CONTEXT_MODE_SCRIPT), "summary", target]
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_analyze_blast_radius(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target, err = _require_str_arg(arguments, "target")
    if err or target is None:
        return err or _error_text("Missing target.")
    cmd = BASE_CMD + [str(CODE_REVIEW_GRAPH_SCRIPT), target]
    if arguments.get("multi_lang"):
        cmd.append("--multi-lang")
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_extract_web_content(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target, err = _require_str_arg(arguments, "target")
    if err or target is None:
        return err or _error_text("Missing target.")
    cmd = BASE_CMD + [str(SCRAPLING_SCRIPT), target]
    if "selector" in arguments and arguments["selector"]:
        cmd.extend(["-s", str(arguments["selector"])])
    if "format" in arguments and arguments["format"]:
        cmd.extend(["-f", str(arguments["format"])])
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_generate_diagram(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    diag_type = str(arguments.get("type") or "flow")
    cmd = BASE_CMD + [str(DIAGRAM_SCRIPT), diag_type]
    if "title" in arguments and arguments["title"]:
        cmd.extend(["--title", str(arguments["title"])])
    if "data" in arguments and arguments["data"]:
        cmd.extend(["--data", str(arguments["data"])])
    if arguments.get("html"):
        cmd.append("--html")
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_humanize_text(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target, err = _require_str_arg(arguments, "target")
    if err or target is None:
        return err or _error_text("Missing target.")
    cmd = BASE_CMD + [str(HUMANIZER_SCRIPT), target]
    if arguments.get("fix"):
        cmd.append("--fix")
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_lookup_ui_ux_design(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    query, err = _require_str_arg(arguments, "query")
    if err or query is None:
        return err or _error_text("Missing query.")
    cmd = BASE_CMD + [str(UI_UX_SEARCH_SCRIPT), "--", query]
    if "category" in arguments and arguments["category"]:
        cmd.extend(["-c", str(arguments["category"])])
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_manage_memory(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    action = str(arguments.get("action") or "summary")
    cmd = BASE_CMD + [str(MEMORY_SCRIPT), action]
    if action == "search":
        query, err = _require_str_arg(arguments, "query")
        if err or query is None:
            return err or _error_text("Missing 'query' for memory search.")
        cmd.append(query)
    elif action == "record":
        topic, err_t = _require_str_arg(arguments, "topic")
        if err_t or topic is None:
            return err_t or _error_text("Missing 'topic' for memory record.")
        note, err_n = _require_str_arg(arguments, "note")
        if err_n or note is None:
            return err_n or _error_text("Missing 'note' for memory record.")
        cmd.extend(["--topic", topic, "--note", note])
        if "project" in arguments and arguments["project"]:
            cmd.extend(["--project", str(arguments["project"])])
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_run_deep_dive_survey(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(DEEP_DIVE_SCRIPT), target]
    if arguments.get("topic"):
        cmd.extend(["--topic", str(arguments["topic"])])
    if arguments.get("scaffold"):
        cmd.append("--scaffold")
    if arguments.get("output"):
        cmd.extend(["--output", str(arguments["output"])])
    if arguments.get("json"):
        cmd.append("--json")
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_continue_work(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(CONTINUE_SCRIPT), target]
    if arguments.get("plan"):
        cmd.extend(["--plan", str(arguments["plan"])])
    if arguments.get("json"):
        cmd.append("--json")
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_generate_3d_model(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    action = str(arguments.get("action") or "doctor")
    if action == "doctor":
        cmd = BASE_CMD + [str(MODEL3D_SCRIPT), "doctor", "--json"]
    elif action == "mcp_snippet":
        cmd = BASE_CMD + [str(MODEL3D_SCRIPT), "mcp-snippet"]
    elif action == "spec":
        cmd = BASE_CMD + [str(MODEL3D_SCRIPT), "spec"]
        if arguments.get("topic"):
            cmd.extend(["--topic", str(arguments["topic"])])
    elif action == "inspect":
        mesh_path, err = _require_str_arg(arguments, "input_file")
        if err or mesh_path is None:
            return err or _error_text("Missing 'input_file' for inspect.")
        cmd = BASE_CMD + [str(MODEL3D_SCRIPT), "inspect", mesh_path]
    elif action == "html_viewer":
        cmd = BASE_CMD + [str(MODEL3D_SCRIPT), "html-viewer"]
        if arguments.get("model_path"):
            cmd.extend(["--model", str(arguments["model_path"])])
        if arguments.get("title"):
            cmd.extend(["--title", str(arguments["title"])])
        if arguments.get("theme"):
            cmd.extend(["--theme", str(arguments["theme"])])
        if arguments.get("out"):
            cmd.extend(["--output", str(arguments["out"])])
    elif action == "sculta":
        cmd = BASE_CMD + [str(MODEL3D_SCRIPT), "sculta"]
        if arguments.get("input_file"):
            cmd.append(str(arguments["input_file"]))
        elif arguments.get("script"):
            cmd.extend(["--script", str(arguments["script"])])
        else:
            return _error_text("Provide 'script' or 'input_file' for action 'sculta'.")
        if arguments.get("out"):
            cmd.extend(["--out", str(arguments["out"])])
        if arguments.get("render"):
            cmd.extend(["--render", str(arguments["render"])])
        if arguments.get("draw"):
            cmd.extend(["--draw", str(arguments["draw"])])
        if arguments.get("unit"):
            cmd.extend(["--unit", str(arguments["unit"])])
        if arguments.get("scene"):
            cmd.append("--scene")
    else:
        return _error_text(f"Unknown generate_3d_model action '{action}'.")

    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _handle_repo_triage_run_gates(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(REPO_TRIAGE_SCRIPT), "gates", "--root", target]
    if arguments.get("only"):
        cmd.extend(["--only", str(arguments["only"])])
    if arguments.get("goal") is not None:
        cmd.extend(["--goal", str(arguments["goal"])])
    if arguments.get("round") is not None:
        cmd.extend(["--record", "--round", str(arguments["round"])])
    output = run_command_tool(cmd, cwd=effective_cwd, timeout=1800)
    return [{"type": "text", "text": output}]


def _handle_repo_triage_record(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    cmd = BASE_CMD + [str(REPO_TRIAGE_SCRIPT), "record", "--root", target]
    flag_map = (
        ("title", "--title"),
        ("category", "--category"),
        ("severity", "--severity"),
        ("confidence", "--confidence"),
        ("evidence", "--evidence"),
        ("location", "--location"),
        ("affected", "--affected"),
        ("cost", "--cost"),
        ("pass", "--pass"),
        ("same_as", "--same-as"),
        ("new_evidence", "--new-evidence"),
        ("hunch", "--hunch"),
        ("id", "--id"),
        ("status", "--status"),
        ("note", "--note"),
        ("method", "--method"),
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
    output = run_command_tool(cmd, cwd=effective_cwd)
    return [{"type": "text", "text": output}]


def _parse_json_or_raw(text: str) -> Any:
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return text


def _handle_repo_triage_verdict(arguments: dict, effective_cwd: Path | None) -> list[dict]:
    target = str(arguments.get("target") or ".")
    if arguments.get("before_round") is not None:
        before = str(arguments["before_round"])
        cmd = BASE_CMD + [str(REPO_TRIAGE_SCRIPT), "status", "--root", target, "--json", "--before-round", before]
        return [{"type": "text", "text": run_command_tool(cmd, cwd=effective_cwd)}]

    status_out = run_command_tool(BASE_CMD + [str(REPO_TRIAGE_SCRIPT), "status", "--root", target, "--json"], cwd=effective_cwd)
    est_out = run_command_tool(BASE_CMD + [str(REPO_TRIAGE_SCRIPT), "estimate", "--root", target, "--json"], cwd=effective_cwd)
    ver_cmd = BASE_CMD + [str(REPO_TRIAGE_SCRIPT), "verdict-template", "--root", target, "--json"]
    if arguments.get("verdict"):
        ver_cmd.extend(["--verdict", str(arguments["verdict"])])
    if arguments.get("include"):
        ver_cmd.extend(["--include", str(arguments["include"])])
    ver_out = run_command_tool(ver_cmd, cwd=effective_cwd)
    combined = {
        "status": _parse_json_or_raw(status_out),
        "estimate": _parse_json_or_raw(est_out),
        "verdict": _parse_json_or_raw(ver_out),
    }
    return [{"type": "text", "text": json.dumps(combined, ensure_ascii=False)}]


TOOL_HANDLERS = {
    "run_linter": _handle_run_linter,
    "run_safe_fixer": _handle_run_safe_fixer,
    "get_symbol_map": _handle_get_symbol_map,
    "clean_mojibake": _handle_clean_mojibake,
    "check_environment_health": _handle_check_environment_health,
    "prune_dead_code": _handle_prune_dead_code,
    "boost_type_annotations": _handle_boost_type_annotations,
    "scan_hallucinated_dependencies": _handle_scan_hallucinated_dependencies,
    "convert_to_markdown": _handle_convert_to_markdown,
    "get_codebase_tree": _handle_get_codebase_tree,
    "search_codebase": _handle_search_codebase,
    "slice_file_lines": _handle_slice_file_lines,
    "redact_git_diff": _handle_redact_git_diff,
    "manage_checkpoints": _handle_manage_checkpoints,
    "sync_rules": _handle_sync_rules,
    "smart_test_runner": _handle_smart_test_runner,
    "analyze_token_budget": _handle_analyze_token_budget,
    "pack_context_bundle": _handle_pack_context_bundle,
    "scan_secrets": _handle_scan_secrets,
    "install_completion_hooks": _handle_install_completion_hooks,
    "audit_variable_names": _handle_audit_variable_names,
    "check_spelling": _handle_check_spelling,
    "grill_user": _handle_grill_user,
    "analyze_type_coverage": _handle_analyze_type_coverage,
    "ui_lint": _handle_ui_lint,
    "ui_evidence_summary": _handle_ui_evidence_summary,
    "manage_skills": _handle_manage_skills,
    "check_links": _handle_check_links,
    "compress_command_output": _handle_compress_command_output,
    "ctx_execute": _handle_ctx_execute,
    "ctx_search_index": _handle_ctx_search_index,
    "ctx_session_summary": _handle_ctx_session_summary,
    "analyze_blast_radius": _handle_analyze_blast_radius,
    "extract_web_content": _handle_extract_web_content,
    "generate_diagram": _handle_generate_diagram,
    "humanize_text": _handle_humanize_text,
    "lookup_ui_ux_design": _handle_lookup_ui_ux_design,
    "manage_memory": _handle_manage_memory,
    "run_deep_dive_survey": _handle_run_deep_dive_survey,
    "continue_work": _handle_continue_work,
    "generate_3d_model": _handle_generate_3d_model,
    "repo_triage_run_gates": _handle_repo_triage_run_gates,
    "repo_triage_record": _handle_repo_triage_record,
    "repo_triage_verdict": _handle_repo_triage_verdict,
}


def _normalize_relative_target(arguments: dict) -> dict:
    """Resolve relative target paths against process CWD when explicit cwd is omitted."""
    if arguments.get("cwd"):
        return arguments
    raw_t = arguments.get("target")
    if isinstance(raw_t, str) and raw_t.strip() and raw_t.strip() != "." and "://" not in raw_t:
        tp = Path(raw_t)
        if not tp.is_absolute():
            updated = dict(arguments)
            updated["target"] = str((Path.cwd() / tp).resolve())
            return updated
    return arguments


def handle_tool_call(name: str, arguments: dict) -> list[dict]:
    if not isinstance(arguments, dict):
        return _error_text("Tool arguments must be a JSON object.")
    raw_cwd = arguments.get("cwd")
    if raw_cwd is not None:
        if not isinstance(raw_cwd, str) or not raw_cwd.strip():
            return _error_text("Parameter 'cwd' must be a non-empty directory path.")
        cwd_path = Path(raw_cwd).expanduser().resolve()
        if not cwd_path.is_dir():
            return _error_text(f"Working directory does not exist: {raw_cwd}")

    effective_cwd = resolve_cwd(arguments)
    norm_args = _normalize_relative_target(arguments)
    handler = TOOL_HANDLERS.get(name)
    if handler:
        try:
            return handler(norm_args, effective_cwd)
        except Exception as exc:
            return _error_text(f"Tool '{name}' failed: {exc}")
    return [{"type": "text", "text": f"Error: Unknown tool '{name}'"}]


def _read_exact_bytes(stream: object, length: int) -> bytes:
    chunks: list[bytes] = []
    remaining = length
    read_fn = getattr(stream, "read")
    while remaining > 0:
        chunk = read_fn(remaining)
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


MCP_PROFILE_TOOLS: dict[str, frozenset[str]] = {
    "core": frozenset({
        "run_linter",
        "run_safe_fixer",
        "smart_test_runner",
        "scan_secrets",
        "scan_hallucinated_dependencies",
        "slice_file_lines",
        "get_symbol_map",
        "search_codebase",
        "compress_command_output",
        "manage_checkpoints",
        "repo_triage_run_gates",
        "repo_triage_verdict",
    }),
    "context": frozenset({
        "get_codebase_tree",
        "get_symbol_map",
        "search_codebase",
        "slice_file_lines",
        "pack_context_bundle",
        "convert_to_markdown",
        "extract_web_content",
        "compress_command_output",
        "ctx_execute",
        "ctx_search_index",
        "ctx_session_summary",
        "manage_memory",
    }),
}


def get_tools_for_profile(profile: str = "all") -> list[dict]:
    """Return the filtered MCP tool definitions for the requested profile."""
    normalized = (profile or "all").strip().lower()
    if normalized == "all":
        return list(TOOLS)
    if normalized not in MCP_PROFILE_TOOLS:
        raise ValueError(f"Unknown MCP profile '{profile}'. Expected one of: all, core, context")
    allowed = MCP_PROFILE_TOOLS[normalized]
    return [tool for tool in TOOLS if tool["name"] in allowed]


def _dispatch_message(msg: object, use_ndjson: bool, tools_list: list[dict] | None = None) -> None:
    active_tools = TOOLS if tools_list is None else tools_list
    if not isinstance(msg, dict):
        send_response(
            {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request: expected JSON object."}},
            use_ndjson=use_ndjson,
        )
        return

    method = msg.get("method")
    msg_id = msg.get("id")

    if method == "initialize":
        send_response(
            {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "ai-dev-tools-mcp", "version": __version__},
                },
            },
            use_ndjson=use_ndjson,
        )
    elif method == "notifications/initialized":
        pass
    elif method == "tools/list":
        send_response(
            {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"tools": active_tools},
            },
            use_ndjson=use_ndjson,
        )
    elif method == "tools/call":
        params = msg.get("params")
        if not isinstance(params, dict):
            send_response(
                {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "error": {"code": -32602, "message": "Invalid params: expected object."},
                },
                use_ndjson=use_ndjson,
            )
            return
        name = params.get("name")
        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(name, str) or not name:
            send_response(
                {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "error": {"code": -32602, "message": "Invalid params: 'name' must be a non-empty string."},
                },
                use_ndjson=use_ndjson,
            )
            return
        if not isinstance(arguments, dict):
            result_blocks = _error_text("Invalid params: 'arguments' must be a JSON object.")
            is_err = True
        else:
            result_blocks = handle_tool_call(name, arguments)
            first_text = result_blocks[0].get("text", "") if result_blocks else ""
            is_err = (name not in TOOL_HANDLERS) or first_text.startswith("Error:") or first_text.startswith("Error executing tool:")
        payload: dict = {"content": result_blocks}
        if is_err:
            payload["isError"] = True
        send_response(
            {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": payload,
            },
            use_ndjson=use_ndjson,
        )
    elif msg_id is not None:
        send_response(
            {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            },
            use_ndjson=use_ndjson,
        )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="ai-dev-tools MCP Server")
    parser.add_argument(
        "--profile",
        choices=("all", "core", "context"),
        default="all",
        help="Tool profile to expose in tools/list (default: all)",
    )
    args, _unknown = parser.parse_known_args(sys.argv[1:] if argv is None else argv)
    active_tools = get_tools_for_profile(args.profile)

    if _is_mocked_io():
        while True:
            line = sys.stdin.readline()
            if not line:
                break
            if line.lower().startswith("content-length:"):
                length = int(line.split(":")[1].strip())
                while True:
                    blank = sys.stdin.readline()
                    if blank in ("\r\n", "\n", ""):
                        break
                raw_body = sys.stdin.read(length)
                msg = json.loads(raw_body)
                use_ndjson = False
            else:
                line_str = line.strip()
                if not line_str:
                    continue
                try:
                    msg = json.loads(line_str)
                except Exception:
                    continue
                use_ndjson = True
            _dispatch_message(msg, use_ndjson=use_ndjson, tools_list=active_tools)
        return

    stdin_buf = sys.stdin.buffer
    while True:
        raw_line = stdin_buf.readline()
        if not raw_line:
            break
        if raw_line.lower().startswith(b"content-length:"):
            try:
                length = int(raw_line.split(b":", 1)[1].strip())
            except ValueError:
                send_response(
                    {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Invalid Content-Length header"}},
                    use_ndjson=False,
                )
                continue
            while True:
                hdr = stdin_buf.readline()
                if hdr in (b"\r\n", b"\n", b""):
                    break
            raw_body = _read_exact_bytes(stdin_buf, length)
            if len(raw_body) < length:
                break
            try:
                msg = json.loads(raw_body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                send_response(
                    {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
                    use_ndjson=False,
                )
                continue
            _dispatch_message(msg, use_ndjson=False, tools_list=active_tools)
        else:
            line_str = raw_line.decode("utf-8", errors="replace").strip()
            if not line_str:
                continue
            try:
                msg = json.loads(line_str)
            except json.JSONDecodeError as exc:
                send_response(
                    {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
                    use_ndjson=True,
                )
                continue
            _dispatch_message(msg, use_ndjson=True, tools_list=active_tools)


if __name__ == "__main__":
    main()

