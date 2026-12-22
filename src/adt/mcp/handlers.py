"""Aggregated MCP tool handler lookup table."""

from __future__ import annotations

from adt.mcp.handlers_core import CORE_HANDLERS, error_text, require_str_arg
from adt.mcp.handlers_extended import EXTENDED_HANDLERS

TOOL_HANDLERS = {**CORE_HANDLERS, **EXTENDED_HANDLERS}

__all__ = ["TOOL_HANDLERS", "error_text", "require_str_arg"]
