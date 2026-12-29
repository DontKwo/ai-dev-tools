"""Extended UI, triage, memory, context-mode, and 3D MCP tool schemas."""

from __future__ import annotations

TOOLS_EXTENDED: list[dict] = [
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
        "description": "Run command or inline script in Context Mode and cap summary lines.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "command_args": {"type": "array", "items": {"type": "string"}, "description": "Command argv"},
                "language": {"type": "string", "description": "Inline script language (python, javascript, powershell, shell)"},
                "code": {"type": "string", "description": "Inline script code to execute cleanly"},
                "max_lines": {"type": "integer", "description": "Line cap (default: 80)"},
                "cwd": {"type": "string", "description": "Working dir"},
            },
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
        "description": "Query UI/UX rules, visual styles, component registries, and Impeccable verbs.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Keywords or verb"},
                "category": {"type": "string", "enum": ["styles", "colors", "typography", "ux", "impeccable", "design-md", "components", "all"], "description": "Catalog"},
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
        "name": "manage_plan",
        "description": "Create, query sequentially (next/step/section/grep), mark, and delete temporary non-repo plans.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["init", "path", "status", "next", "step", "section", "lines", "grep", "mark", "add-step", "append-note", "finish", "list"],
                    "description": "Plan operation",
                },
                "workspace": {"type": "string", "description": "Workspace root (default: .)"},
                "name": {"type": "string", "description": "Optional plan slug suffix"},
                "topic": {"type": "string", "description": "Plan title (for init or add-step)"},
                "goal": {"type": "string", "description": "Goal statement (for init)"},
                "context_text": {"type": "string", "description": "Context & Goal text (for init)"},
                "steps": {"type": "array", "items": {"type": "object"}, "description": "Step list [{title, verify, files, details}] for init"},
                "step_number": {"type": "integer", "description": "Step number (for step/mark/append-note)"},
                "status": {"type": "string", "enum": ["pending", "in-progress", "done", "tested", "verified", "blocked", "skipped"], "description": "Target status (for mark)"},
                "query": {"type": "string", "description": "Section, line range, or grep query"},
                "context": {"type": "boolean", "description": "Include Context & Goal section"},
                "above": {"type": "integer", "description": "Lines above match/step"},
                "below": {"type": "integer", "description": "Lines below match/step"},
                "note": {"type": "string", "description": "Note text"},
                "verify": {"type": "string", "description": "Verify clause for add-step"},
                "after": {"type": "integer", "description": "Insert after step N"},
                "to_context": {"type": "boolean", "description": "Append note to Context & Goal"},
                "force": {"type": "boolean", "description": "Force overwrite or deletion"},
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
