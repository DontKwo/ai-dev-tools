"""Profile-filtered MCP tool catalog assembler."""

from __future__ import annotations

from adt.mcp.catalog_core import TOOLS_CORE
from adt.mcp.catalog_extended import TOOLS_EXTENDED

TOOLS: list[dict] = TOOLS_CORE + TOOLS_EXTENDED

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
        "manage_plan",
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
