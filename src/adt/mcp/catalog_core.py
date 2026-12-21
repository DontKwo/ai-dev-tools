"""Core verification, linting, context, and sync tool schemas for the MCP catalog."""

from __future__ import annotations

TOOLS_CORE: list[dict] = [
    {
        "name": "run_linter",
        "description": "Run 155-rule polyglot AST, UI, repo, and style linter.",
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
]
