"""Unified CLI entry point for Developer AI Development Tools."""

from __future__ import annotations

import runpy
import subprocess
import sys
from pathlib import Path

if __package__ in (None, ""):
    _pkg_parent = str(Path(__file__).resolve().parent.parent)
    if _pkg_parent not in sys.path:
        sys.path.insert(0, _pkg_parent)

from scripts.paths import get_package_root, get_scripts_dir  # noqa: 12

REPO_ROOT = get_package_root()
SCRIPTS_DIR = get_scripts_dir()

COMMAND_MAP: dict[str, str] = {
    "doctor": "doctor.py",
    "lint": "ai_linter.py",
    "fix": "lint_fixer.py",
    "ui": "aiui.py",
    "skills": "skills_manager.py",
    "config": "configure.py",
    "apply": "apply_config.py",
    "detect": "apply_config.py",
    "uninstall": "apply_config.py",
    "gui": "setup_gui.py",
    "checkpoint": "rollback.py",
    "secrets": "secret_sanitizer.py",
    "test": "smart_test_runner.py",
    "deps": "check_dependencies.py",
    "boost": "boost_types.py",
    "clean": "clean_encoding.py",
    "repo-map": "repo_map.py",
    "tree": "dir_overview.py",
    "slice": "slice_file.py",
    "context": "pack_context.py",
    "ctx": "context_mode.py",
    "compress": "token_compressor.py",
    "graph": "code_review_graph.py",
    "tokens": "token_budget.py",
    "diff": "redact_diff.py",
    "search": "fast_search.py",
    "md": "to_markdown.py",
    "grill": "grill_user.py",
    "prune": "prune_dead_code.py",
    "vars": "check_variable_names.py",
    "spell": "spell_checker.py",
    "type-coverage": "type_coverage.py",
    "sync": "sync_rules.py",
    "hooks": "install_antigravity_hooks.py",
    "git-hooks": "install_hooks.py",
    "links": "link_checker.py",
    "todos": "todo_finder.py",
    "licenses": "license_checker.py",
    "complexity": "ast_complexity.py",
    "changelog": "changelog_generator.py",
    "imports": "import_graph.py",
    "branches": "branch_auditor.py",
    "env": "env_validator.py",
    "dead-assets": "dead_assets.py",
    "unused": "unused_symbols.py",
    "git-summary": "git_summary.py",
    "grep": "grep_keywords.py",
    "schema": "schema_validator.py",
    "tables": "format_tables.py",
    "minify": "minify_instructions.py",
    "benchmark": "benchmark_runner.py",
    "standardize": "repo_standardizer.py",
    "init-repo": "repo_standardizer.py",
    "status-all": "repo_standardizer.py",
    "screenshots": "capture_screenshots.py",
    "crop-icons": "crop_icons.py",
    "scrape": "scrapling_tool.py",
    "diagram": "diagram_generator.py",
    "3d": "model3d_tool.py",
    "humanize": "humanizer_tool.py",
    "memory": "memory_tool.py",
    "design": "ui_ux_search.py",
    "deep-dive": "deep_dive.py",
    "continue": "continue_work.py",
    "repo-triage": "repo_triage.py",
}

COMMAND_ALIASES: dict[str, str] = {
    "repo": "repo-map",
    "rtk": "compress",
    "context-mode": "ctx",
    "review-graph": "graph",
    "blast-radius": "graph",
    "rollback": "checkpoint",
    "sec": "secrets",
    "types": "type-coverage",
    "types-coverage": "type-coverage",
    "init": "config",
    "wizard": "config",
    "scrapling": "scrape",
    "diagrams": "diagram",
    "svg": "diagram",
    "sculta": "3d",
    "cad": "3d",
    "stl": "3d",
    "threejs": "3d",
    "human": "humanize",
    "mem": "memory",
    "ui-search": "design",
    "survey": "deep-dive",
    "deepdive": "deep-dive",
    "resume": "continue",
}


def print_usage() -> None:
    print("adt / aitools: Unified AI Development Tools Suite\n")
    print("Usage: adt <command> [options...]\n")
    print("Core & Verification:")
    print("  doctor        Run diagnostics on environment, tool configs, and skills")
    print("  lint          Run 115-rule AST, UI, repo standards, and writing style linter (--profile safe|standard|strict)")
    print("  fix           Run deterministic mechanical auto-fixers")
    print("  ui            Multi-framework UI manifest, evidence, and audit manager")
    print("  test          Run smart AST-driven test runner")
    print("  deps          Scan for hallucinated or missing dependencies")
    print("  secrets       Scan files for leaked credentials and sensitive tokens")
    print("  checkpoint    Manage workspace snapshot checkpoints (save, restore, diff)")
    print("  clean         Clean double-encoded UTF-8 and mojibake text\n")
    print("Codebase Health & Typing:")
    print("  boost         Auto-boost type annotations on Python files")
    print("  prune         Prune dead code and unreferenced functions")
    print("  vars          Audit single-letter and uninformative identifiers")
    print("  spell         Audit code identifiers and comments for spelling errors")
    print("  type-coverage Calculate type annotation coverage percentages")
    print("  grill         Interrogate plans, architecture, and tradeoffs")
    print("  deep-dive     Survey repository, spot defects/UI friction, and scaffold design doc")
    print("  continue      Inspect live files and state to finish interrupted plans after cutoff")
    print("  repo-triage   Run gates, keep an evidence ledger, and end audits with one verdict\n")
    print("Context & Optimization:")
    print("  repo-map      Generate compact AST symbol and dependency trees")
    print("  compress      Compress noisy terminal and test output (RTK filter)")
    print("  ctx           Run Context Mode bounded exec, FTS5 search, and session logs")
    print("  graph         Build code review graph and transitive blast-radius impact")
    print("  tree          Display token-efficient directory hierarchy")
    print("  slice         Extract targeted line ranges from source files")
    print("  context       Bundle files into prompt packages with token counts")
    print("  tokens        Calculate token budgets and per-file token usage")
    print("  diff          Compress git diffs for prompt context")
    print("  search        Fast regex search with context lines and file filters")
    print("  links         Audit markdown links, anchors, and release download targets")
    print("  md            Convert documents (PDF, DOCX, XLSX, HTML) to Markdown")
    print("  scrape        Extract clean markdown and tables from web pages (Scrapling)")
    print("  diagram       Generate self-contained SVG/HTML architecture & flow diagrams")
    print("  3d            Generate watertight CAD/meshes (Sculta), inspect, and emit Three.js HTML viewers")
    print("  humanize      Audit and clean AI writing tells from documentation")
    print("  design        Search UI/UX Pro Max catalogs, styles, and Impeccable verbs")
    print("  memory        Search and record two-tier persistent memory and preferences\n")
    print("Configuration & Setup:")
    print("  apply         Apply declarative YAML configuration to workspace")
    print("  detect        Detect existing AI tools and recommended settings in workspace")
    print("  uninstall     Cleanly remove AI-dev-tools rules and restore backups")
    print("  gui           Launch standalone configuration wizard GUI")
    print("  standardize   Scaffold unified README, license, security, and install docs")
    print("  init-repo     Initialize full compliant repository layout and CI workflow")
    print("  status-all    Audit all owned repositories against unification standards")
    print("  screenshots   Capture headless desktop/web screenshots into PNG")
    print("  crop-icons    Crop dual-brand banners and square icons from logo sources")
    print("  init          Run interactive setup wizard with profile selection")
    print("  init-config   Generate default .aitools.toml declarative configuration file")
    print("  skills        Inspect, toggle, and sync agent skills across editors")
    print("  config        Configure AI tool instruction files, MCP servers, and skills")
    print("  sync          Synchronize instruction files across all installed tools")
    print("  hooks         Install pre-commit and Antigravity task hooks")
    print("  git-hooks     Install or remove git pre-commit lint hook\n")
    print("Project Audits:")
    print("  todos         Find TODO/FIXME/HACK comments")  # noqa: 91
    print("  licenses      Check licenses of declared PyPI and npm dependencies")
    print("  complexity    Report AST cyclomatic complexity per function")
    print("  changelog     Generate a changelog between git refs")
    print("  imports       Build an import graph (optional DOT output)")
    print("  branches      Audit and prune merged git branches")
    print("  env           Compare .env against .env.example")
    print("  dead-assets   Find unreferenced asset files")
    print("  unused        Find unused private functions and local variables")
    print("  git-summary   Summarize git repository state")
    print("  grep          Keyword and regex search with skip-dir defaults")
    print("  schema        Validate JSON data against a JSON schema")
    print("  tables        Check or write aligned Markdown tables")
    print("  minify        Compact AI instruction files for token savings")
    print("  benchmark     Time a command over repeated iterations\n")
    print("Pass --help after any command for detailed options (e.g. 'adt ui --help').")


def handle_lint_args(args: list[str]) -> list[str]:
    profile_name: str | None = None
    filtered_args: list[str] = []
    idx = 0
    while idx < len(args):
        arg = args[idx]
        if arg == "--profile" and idx + 1 < len(args):
            profile_name = args[idx + 1]
            idx += 2
        elif arg.startswith("--profile="):
            profile_name = arg.split("=", 1)[1]
            idx += 1
        else:
            filtered_args.append(arg)
            idx += 1

    if not profile_name:
        return filtered_args

    from scripts.tools_config import resolve_linter_profile  # noqa: 12, 13

    profile = resolve_linter_profile(profile_name)
    level = profile.get("level", "strict")
    skip_codes = [str(c) for c in profile.get("skip", []) if str(c).isdigit()]

    has_level = any(a == "--level" or a.startswith("--level=") for a in filtered_args)
    if not has_level:
        filtered_args.extend(["--level", level])

    if skip_codes:
        has_skip = False
        new_args: list[str] = []
        skip_pos = -1
        for pos, a in enumerate(filtered_args):
            if a == "--skip" and pos + 1 < len(filtered_args):
                has_skip = True
                skip_pos = pos + 1
            elif a.startswith("--skip="):
                has_skip = True
                prefix, existing = a.split("=", 1)
                existing_codes = [c.strip() for c in existing.split(",") if c.strip()]
                combined = sorted(list(set(existing_codes + skip_codes)))
                new_args.append(f"--skip={','.join(combined)}")
                continue
            new_args.append(a)

        if has_skip and skip_pos != -1:
            existing = new_args[skip_pos]
            existing_codes = [c.strip() for c in existing.split(",") if c.strip()]
            combined = sorted(list(set(existing_codes + skip_codes)))
            new_args[skip_pos] = ",".join(combined)
            return new_args
        if not has_skip:
            filtered_args.extend(["--skip", ",".join(skip_codes)])
            return filtered_args
        return new_args

    return filtered_args


def run_target_script(script_name: str, args: list[str]) -> int:
    script_path = SCRIPTS_DIR / script_name
    if not script_path.is_file():
        print(f"Error: Target script not found: {script_path}", file=sys.stderr)
        return 1

    if getattr(subprocess.run, "__module__", "") != "subprocess":
        cmd = [sys.executable, str(script_path)] + args
        result = subprocess.run(cmd, check=False)
        return result.returncode

    saved_argv = sys.argv[:]
    sys.argv = [str(script_path)] + list(args)
    try:
        runpy.run_path(str(script_path), run_name="__main__")
        return 0
    except SystemExit as exc:
        if exc.code is None:
            return 0
        return exc.code if isinstance(exc.code, int) else 1
    finally:
        sys.argv = saved_argv


def main(argv: list[str] | None = None) -> int:
    raw_args = sys.argv[1:] if argv is None else argv
    if not raw_args or raw_args[0] in ("-h", "--help", "help"):
        print_usage()
        return 0

    subcmd = raw_args[0].lower()
    subcmd = COMMAND_ALIASES.get(subcmd, subcmd)
    rest = raw_args[1:]

    if subcmd == "init-config" or (subcmd == "config" and "--default" in rest):
        target = Path.cwd() / ".aitools.toml"
        if target.exists():
            print(f"[!] Target file already exists: {target}")
            return 0
        from scripts.tools_config import generate_default_config  # noqa: 12, 13

        target.write_text(generate_default_config(), encoding="utf-8")
        print(f"[OK] Generated configuration template at: {target}")
        return 0

    if subcmd not in COMMAND_MAP:
        print(f"Unknown command: '{subcmd}'. Run 'adt --help' for available commands.", file=sys.stderr)
        return 1

    if subcmd == "lint":
        from scripts.lint_report_view import run_lint_with_view  # noqa: 12, 13

        rest = handle_lint_args(rest)
        code = run_lint_with_view(rest)
        if argv is None:
            sys.exit(code)
        return code
    if subcmd == "uninstall":
        rest = ["--uninstall"] + rest
    elif subcmd == "detect":
        rest = ["--detect", "--dry-run"] + rest
    elif subcmd == "standardize":
        rest = ["standardize"] + rest
    elif subcmd == "init-repo":
        rest = ["init-repo"] + rest
    elif subcmd == "status-all":
        rest = ["status-all"] + rest

    code = run_target_script(COMMAND_MAP[subcmd], rest)
    if argv is None:
        sys.exit(code)
    return code


if __name__ == "__main__":
    main()
