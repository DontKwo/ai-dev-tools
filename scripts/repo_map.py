#!/usr/bin/env python3
"""Token-efficient Symbol and Dependency Map Generator.
Builds a compressed AST-level structural map of codebases for LLM context.
"""
import argparse
import ast
import os
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception as reconf_err:
        _ = reconf_err

MAX_MAP_FILE_BYTES = 1_048_576

DEFAULT_SKIP_DIRS = {
    ".git", ".venv", "venv", "__pycache__", "node_modules", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "dist", "build", ".next", ".nuxt", ".cache", "target", "vendor",
    ".agent", ".agents", ".claude", ".cline", ".codex", ".cursor", ".windsurf",
}

SUPPORTED_EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".rs", ".go", ".cpp", ".hpp", ".h",
    ".kt", ".kts", ".java", ".cs", ".swift", ".dart", ".vue", ".svelte", ".ps1",
}


def extract_python_symbols(path: Path) -> dict:
    try:
        source = path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(source)
    except Exception:
        return {}

    symbols = {"imports": [], "classes": {}, "functions": []}

    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                symbols["imports"].append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = ", ".join(alias_node.name for alias_node in node.names)
            symbols["imports"].append(f"{node.module}: {names}")
        elif isinstance(node, ast.FunctionDef) or isinstance(node, ast.AsyncFunctionDef):
            sig = _format_func_sig(node)
            doc = ast.get_docstring(node)
            summary = doc.splitlines()[0] if doc else ""
            symbols["functions"].append((sig, summary))
        elif isinstance(node, ast.ClassDef):
            methods = []
            doc = ast.get_docstring(node)
            summary = doc.splitlines()[0] if doc else ""
            bases = [ast.unparse(base_node) for base_node in node.bases]
            base_str = f"({', '.join(bases)})" if bases else ""
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    m_sig = _format_func_sig(item)
                    methods.append(m_sig)
            symbols["classes"][f"{node.name}{base_str}"] = (summary, methods)

    return symbols


def extract_regex_symbols(path: Path) -> dict[str, list[str]]:
    try:
        source_code = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return {}

    symbols: dict[str, list[str]] = {"classes": [], "functions": [], "exports": []}
    suffix = path.suffix.lower()

    if suffix in {".js", ".jsx", ".ts", ".tsx"}:
        class_pattern = re.compile(r"^\s*(?:export\s+)?class\s+([A-Za-z0-9_$]+)", re.MULTILINE)
        func_pattern = re.compile(
            r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z0-9_$]+)\s*\(|"
            r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z0-9_$]+)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z0-9_$]+)\s*=>",
            re.MULTILINE,
        )
        export_pattern = re.compile(r"^\s*export\s+(?:default\s+)?(?:const|let|var|function|class)?\s*([A-Za-z0-9_$]+)?", re.MULTILINE)

        for match in class_pattern.finditer(source_code):
            symbols["classes"].append(match.group(1))

        for match in func_pattern.finditer(source_code):
            func_name = match.group(1) or match.group(2)
            if func_name:
                symbols["functions"].append(func_name)

        for match in export_pattern.finditer(source_code):
            export_name = match.group(1)
            if export_name:
                symbols["exports"].append(export_name)

    elif suffix == ".rs":
        type_pattern = re.compile(
            r"^\s*(?:pub\s+)?(?:struct|enum|trait)\s+([A-Za-z0-9_]+)|"
            r"^\s*(?:pub\s+)?impl(?:<[^>]*>)?\s+(?:[A-Za-z0-9_]+\s+for\s+)?([A-Za-z0-9_]+)",
            re.MULTILINE,
        )
        fn_pattern = re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+([A-Za-z0-9_]+)\s*\(", re.MULTILINE)

        for match in type_pattern.finditer(source_code):
            cls_name = match.group(1) or match.group(2)
            if cls_name:
                symbols["classes"].append(cls_name)

        for match in fn_pattern.finditer(source_code):
            symbols["functions"].append(match.group(1))

    elif suffix == ".go":
        type_pattern = re.compile(r"^\s*type\s+([A-Za-z0-9_]+)\s+(?:struct|interface)", re.MULTILINE)
        func_pattern = re.compile(r"^\s*func\s+(?:\([^)]+\)\s+)?([A-Za-z0-9_]+)\s*\(", re.MULTILINE)

        for match in type_pattern.finditer(source_code):
            symbols["classes"].append(match.group(1))

        for match in func_pattern.finditer(source_code):
            symbols["functions"].append(match.group(1))

    elif suffix in {".cpp", ".hpp", ".h"}:
        type_pattern = re.compile(r"^\s*(?:class|struct|namespace)\s+([A-Za-z0-9_]+)", re.MULTILINE)
        func_pattern = re.compile(
            r"^\s*(?:template\s*<[^>]*>\s*)?"
            r"(?:(?:inline|virtual|static|constexpr|explicit|friend|extern\s+\"C\"|extern)\s+)*"
            r"(?:[A-Za-z0-9_:]+(?:<[^>]+>)?[\s\*&]+)*"
            r"(~?[A-Za-z0-9_]+(?:::~?[A-Za-z0-9_]+)*)\s*\(",
            re.MULTILINE,
        )

        for match in type_pattern.finditer(source_code):
            symbols["classes"].append(match.group(1))

        for match in func_pattern.finditer(source_code):
            symbols["functions"].append(match.group(1))

    elif suffix in {".kt", ".kts"}:
        for match in re.finditer(r"^\s*(?:class|interface|object|data\s+class|sealed\s+class)\s+([A-Za-z0-9_]+)", source_code, re.MULTILINE):
            symbols["classes"].append(match.group(1))
        for match in re.finditer(r"^\s*(?:suspend\s+)?fun\s+(?:<[^>]*>\s*)?([A-Za-z0-9_]+)\s*\(", source_code, re.MULTILINE):
            symbols["functions"].append(match.group(1))

    elif suffix in {".java", ".cs"}:
        for match in re.finditer(r"^\s*(?:public|private|protected|internal|abstract|sealed|static|\s)*(?:class|interface|struct|record|enum)\s+([A-Za-z0-9_]+)", source_code, re.MULTILINE):
            symbols["classes"].append(match.group(1))
        for match in re.finditer(r"^\s*(?:public|private|protected|internal|static|async|virtual|override|\s)+[A-Za-z0-9_<>\[\]?]+\s+([A-Za-z0-9_]+)\s*\(", source_code, re.MULTILINE):
            if match.group(1) not in {"if", "for", "while", "switch", "catch", "return"}:
                symbols["functions"].append(match.group(1))

    elif suffix in {".swift", ".dart"}:
        for match in re.finditer(r"^\s*(?:public|private|internal|final|abstract|\s)*(?:class|struct|enum|protocol|actor|extension|mixin)\s+([A-Za-z0-9_]+)", source_code, re.MULTILINE):
            symbols["classes"].append(match.group(1))
        fn_rx = r"^\s*(?:public|private|internal|override|\s)*func\s+([A-Za-z0-9_]+)\s*\(" if suffix == ".swift" else r"^\s*(?:Future<[^>]+>|Stream<[^>]+>|void|int|double|String|bool|Widget|[A-Z]\w*)\s+([a-zA-Z_]\w*)\s*\("
        for match in re.finditer(fn_rx, source_code, re.MULTILINE):
            symbols["functions"].append(match.group(1))

    elif suffix in {".vue", ".svelte"}:
        for match in re.finditer(r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z0-9_$]+)\s*\(", source_code, re.MULTILINE):
            symbols["functions"].append(match.group(1))

    elif suffix == ".ps1":
        for match in re.finditer(r"^\s*(?:function|filter)\s+([A-Za-z0-9_-]+)", source_code, re.MULTILINE | re.IGNORECASE):
            symbols["functions"].append(match.group(1))

    return symbols


def _format_func_sig(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    args = []
    for arg_node in getattr(node.args, "posonlyargs", []):
        ann = f": {ast.unparse(arg_node.annotation)}" if arg_node.annotation else ""
        args.append(f"{arg_node.arg}{ann}")
    if getattr(node.args, "posonlyargs", []):
        args.append("/")
    for arg_node in node.args.args:
        ann = f": {ast.unparse(arg_node.annotation)}" if arg_node.annotation else ""
        args.append(f"{arg_node.arg}{ann}")
    if node.args.vararg is not None:
        ann = f": {ast.unparse(node.args.vararg.annotation)}" if node.args.vararg.annotation else ""
        args.append(f"*{node.args.vararg.arg}{ann}")
    elif node.args.kwonlyargs:
        args.append("*")
    for arg_node in node.args.kwonlyargs:
        ann = f": {ast.unparse(arg_node.annotation)}" if arg_node.annotation else ""
        args.append(f"{arg_node.arg}{ann}")
    if node.args.kwarg is not None:
        ann = f": {ast.unparse(node.args.kwarg.annotation)}" if node.args.kwarg.annotation else ""
        args.append(f"**{node.args.kwarg.arg}{ann}")
    ret_str = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    prefix = "async " if isinstance(node, ast.AsyncFunctionDef) else ""
    return f"{prefix}def {node.name}({', '.join(args)}){ret_str}"


def _is_text_within_cap(path: Path) -> bool:
    try:
        if path.stat().st_size > MAX_MAP_FILE_BYTES:
            return False
        with open(path, "rb") as fh:
            return b"\x00" not in fh.read(1024)
    except OSError:
        return False


def generate_map(root: Path, max_lines: int = 300) -> str:
    lines = [f"# Codebase Symbol & Dependency Map: {root.name}"]
    lines.append(f"# Generated for fast token-efficient AI context\n")

    files: list[Path] = []
    if root.is_file():
        base_root = root.parent
        if root.suffix.lower() in SUPPORTED_EXTENSIONS and _is_text_within_cap(root):
            files.append(root)
    else:
        base_root = root
        stack = [root]
        while stack:
            cur_dir = stack.pop()
            try:
                with os.scandir(cur_dir) as entries:
                    subdirs: list[Path] = []
                    for entry in entries:
                        if entry.is_dir(follow_symlinks=False):
                            if entry.name not in DEFAULT_SKIP_DIRS:
                                subdirs.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            suf = os.path.splitext(entry.name)[1].lower()
                            if suf in SUPPORTED_EXTENSIONS:
                                p = Path(entry.path)
                                if _is_text_within_cap(p):
                                    files.append(p)
                    stack.extend(subdirs)
            except OSError:
                continue

    files.sort(key=lambda f: f.relative_to(base_root).as_posix())

    for f in files:
        if len(lines) >= max_lines:
            lines.append("... [truncated to fit token budget]")
            break

        rel_path = f.relative_to(base_root).as_posix()
        if f.suffix.lower() == ".py":
            syms = extract_python_symbols(f)
            if not syms or (not syms["classes"] and not syms["functions"]):
                continue

            lines.append(f"{rel_path}:")
            if syms["imports"]:
                lines.append(f"  imports: {', '.join(syms['imports'][:5])}")
            for cls_name, (doc, methods) in syms["classes"].items():
                doc_part = f" - {doc}" if doc else ""
                lines.append(f"  class {cls_name}{doc_part}")
                for m in methods[:8]:
                    lines.append(f"    {m}")
            for sig, doc in syms["functions"][:10]:
                doc_part = f" - {doc}" if doc else ""
                lines.append(f"  {sig}{doc_part}")
            lines.append("")
        else:
            regex_syms = extract_regex_symbols(f)
            has_regex_syms = any(regex_syms.values())
            if not has_regex_syms:
                continue
            lines.append(f"{rel_path}:")
            if regex_syms.get("exports"):
                lines.append(f"  exports: {', '.join(regex_syms['exports'][:5])}")
            for cls_name in regex_syms.get("classes", [])[:8]:
                lines.append(f"  class/type {cls_name}")
            for func_name in regex_syms.get("functions", [])[:10]:
                lines.append(f"  fn {func_name}")
            lines.append("")

    return "\n".join(lines)


def render_repo_map(root: Path, max_lines: int = 300) -> str:
    return generate_map(root, max_lines=max_lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate compact AST symbol and dependency map.")
    parser.add_argument("path", nargs="?", default=".", help="Root directory to analyze")
    parser.add_argument("--max-lines", type=int, default=300, help="Maximum lines in output (default: 300)")
    parser.add_argument("--output", "-o", help="Output file path (default: stdout)")
    args = parser.parse_args()

    root = Path(args.path).resolve()
    result = generate_map(root, max_lines=args.max_lines)

    if args.output:
        Path(args.output).write_text(result, encoding="utf-8")
        print(f"Symbol map written to {args.output}")
    else:
        print(result)


if __name__ == "__main__":
    main()
