"""Unified CLI entry point for Developer AI Development Tools."""

from __future__ import annotations

import importlib.util
import runpy
import sys
from pathlib import Path

from adt.paths import get_package_root  # noqa: 12

REPO_ROOT = get_package_root()

COMMAND_MAP: dict[str, str] = {
    "doctor": "adt.cli.doctor",
    "pi": "adt.cli.pi",
    "lint": "adt.linter.engine",
    "fix": "adt.linter.fixer",
    "ui": "adt.linter.ui_audit",
    "skills": "adt.sync.skills_manager",
    "config": "adt.sync.configure",
    "apply": "adt.sync.apply_config",
    "detect": "adt.sync.apply_config",
    "uninstall": "adt.sync.apply_config",
    "gui": "adt.tools.setup_gui",
    "checkpoint": "adt.cli.rollback",
    "secrets": "adt.tools.secret_sanitizer",
    "test": "adt.tools.smart_test_runner",
    "deps": "adt.tools.check_dependencies",
    "boost": "adt.tools.boost_types",
    "clean": "adt.tools.clean_encoding",
    "repo-map": "adt.context.repo_map",
    "tree": "adt.context.dir_overview",
    "slice": "adt.context.slice_file",
    "context": "adt.context.pack_context",
    "ctx": "adt.context.context_mode",
    "compress": "adt.context.token_compressor",
    "graph": "adt.context.code_review_graph",
    "tokens": "adt.context.token_budget",
    "diff": "adt.context.redact_diff",
    "search": "adt.context.fast_search",
    "md": "adt.tools.to_markdown",
    "grill": "adt.triage.grill_user",
    "prune": "adt.tools.prune_dead_code",
    "vars": "adt.tools.check_variable_names",
    "spell": "adt.tools.spell_checker",
    "type-coverage": "adt.tools.type_coverage",
    "sync": "adt.sync.sync_rules",
    "hooks": "adt.sync.install_antigravity_hooks",
    "git-hooks": "adt.sync.install_hooks",
    "links": "adt.tools.link_checker",
    "todos": "adt.tools.todo_finder",
    "licenses": "adt.tools.license_checker",
    "complexity": "adt.tools.ast_complexity",
    "changelog": "adt.context.changelog_generator",
    "imports": "adt.tools.import_graph",
    "branches": "adt.context.branch_auditor",
    "env": "adt.tools.env_validator",
    "dead-assets": "adt.tools.dead_assets",
    "unused": "adt.tools.unused_symbols",
    "git-summary": "adt.context.git_summary",
    "grep": "adt.context.grep_keywords",
    "schema": "adt.tools.schema_validator",
    "tables": "adt.tools.format_tables",
    "minify": "adt.context.minify_instructions",
    "benchmark": "adt.cli.benchmark",
    "standardize": "adt.cli.standardize",
    "init-repo": "adt.cli.standardize",
    "status-all": "adt.cli.standardize",
    "screenshots": "adt.tools.capture_screenshots",
    "crop-icons": "adt.tools.crop_icons",
    "scrape": "adt.tools.scrapling_tool",
    "diagram": "adt.tools.diagram_generator",
    "3d": "adt.tools.model3d_tool",
    "re": "adt.tools.re_tool",
    "humanize": "adt.tools.humanizer_tool",
    "memory": "adt.context.memory_tool",
    "plan": "adt.context.plan_tool",
    "inspect": "adt.tools.instruction_inspector",
    "design": "adt.tools.ui_ux_search",
    "deep-dive": "adt.triage.deep_dive",
    "continue": "adt.triage.continue_work",
    "repo-triage": "adt.triage.repo_triage",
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
    "rea": "re",
    "reverse-engineer": "re",
    "human": "humanize",
    "mem": "memory",
    "ui-search": "design",
    "survey": "deep-dive",
    "deepdive": "deep-dive",
    "resume": "continue",
    "plans": "plan",
}


def print_usage() -> None:
    print("adt / aitools: Unified AI Development Tools Suite\n")
    print("Usage: adt <command> [options...]\n")
    print("Core & Verification:")
    print("  doctor        Run diagnostics on environment, tool configs, and skills")
    print("  pi setup      Configure Pi instructions, skills, MCP, and its launcher")
    print("  lint          Run 155-rule AST, UI, repo standards, and writing style linter (--profile safe|standard|strict)")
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
    print("  plan          Manage temporary sequential plans outside repos (init, next, mark, finish)")
    print("  inspect       Discover, diff, and summarize AI instruction files and linter rules")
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
    print("  re            Inspect binaries, ASAR/JS bundles, and probe REA reverse-engineering toolchains")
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

    from adt.tools_config import resolve_linter_profile  # noqa: 12, 13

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


def run_target_script(module_name: str, args: list[str]) -> int:
    saved_argv = sys.argv[:]
    sys.argv = [module_name] + list(args)
    try:
        if importlib.util.find_spec(module_name) is None:
            print(f"Error: Target module not found: {module_name}", file=sys.stderr)
            return 1
        runpy.run_module(module_name, run_name="__main__", alter_sys=True)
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
        from adt.tools_config import generate_default_config  # noqa: 12, 13

        target.write_text(generate_default_config(), encoding="utf-8")
        print(f"[OK] Generated configuration template at: {target}")
        return 0

    if subcmd not in COMMAND_MAP:
        print(f"Unknown command: '{subcmd}'. Run 'adt --help' for available commands.", file=sys.stderr)
        return 1

    if subcmd == "lint":
        from adt.linter.report_view import run_lint_with_view  # noqa: 12, 13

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
