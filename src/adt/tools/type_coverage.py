"""AST-based type annotation coverage analyzer for Python sources."""

import argparse
import ast
import os
import sys
from pathlib import Path
from typing import List, Optional

from adt.report_format import format_keyed_findings

IGNORED_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", "build", "dist", ".pytest_cache", ".ruff_cache"}
MAX_SOURCE_BYTES = 5 * 1024 * 1024


class CoverageVisitor(ast.NodeVisitor):
    """Visits Python AST functions and tallies parameter and return annotation coverage."""

    def __init__(self, filepath: str) -> None:
        self.filepath = filepath
        self.functions_count = 0
        self.params_count = 0
        self.params_annotated = 0
        self.returns_count = 0
        self.returns_annotated = 0
        self.unannotated_funcs: List[str] = []

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._process_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._process_function(node)

    def _process_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.functions_count += 1
        name = getattr(node, "name", "<unknown>")
        has_missing = False

        args = node.args
        all_args = args.posonlyargs + args.args + args.kwonlyargs
        if args.vararg:
            all_args.append(args.vararg)
        if args.kwarg:
            all_args.append(args.kwarg)

        for arg in all_args:
            if arg.arg in ("self", "cls") and not arg.annotation:
                continue
            self.params_count += 1
            if arg.annotation is not None:
                self.params_annotated += 1
            else:
                has_missing = True

        if name != "__init__":
            self.returns_count += 1
            if getattr(node, "returns", None) is not None:
                self.returns_annotated += 1
            else:
                has_missing = True

        if has_missing:
            self.unannotated_funcs.append(f"{self.filepath}:{getattr(node, 'lineno', 0)} {name}")

        self.generic_visit(node)


def analyze_file(filepath: str) -> CoverageVisitor:
    path = Path(filepath)
    if path.stat().st_size > MAX_SOURCE_BYTES:
        raise ValueError(f"File exceeds {MAX_SOURCE_BYTES} byte limit")
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=filepath)
    visitor = CoverageVisitor(filepath)
    visitor.visit(tree)
    return visitor


def _collect_python_files(target_path: Path) -> List[Path]:
    if target_path.is_file():
        return [target_path] if target_path.suffix == ".py" and not target_path.is_symlink() else []
    if not target_path.is_dir():
        return []
    collected: List[Path] = []
    for cur_root, dirs, filenames in os.walk(target_path, followlinks=False):
        cur_path = Path(cur_root)
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS and not (cur_path / d).is_symlink())
        for fname in sorted(filenames):
            if not fname.endswith(".py"):
                continue
            cand = cur_path / fname
            if not cand.is_symlink() and cand.is_file():
                collected.append(cand)
    return collected


def main(args: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Type Coverage Analyzer")
    parser.add_argument("target", nargs="?", default=".", help="Target directory or file")
    parsed_args = parser.parse_args(args)

    target_path = Path(parsed_args.target).resolve()
    if not target_path.exists():
        sys.stderr.write(f"Error: Target path does not exist: {target_path}\n")
        return 1

    files_to_check = _collect_python_files(target_path)

    total_funcs = 0
    total_params = 0
    total_params_ann = 0
    total_returns = 0
    total_returns_ann = 0
    all_unannotated: List[str] = []

    for f in files_to_check:
        try:
            visitor = analyze_file(str(f))
            total_funcs += visitor.functions_count
            total_params += visitor.params_count
            total_params_ann += visitor.params_annotated
            total_returns += visitor.returns_count
            total_returns_ann += visitor.returns_annotated
            all_unannotated.extend(visitor.unannotated_funcs)
        except (OSError, UnicodeDecodeError, SyntaxError, ValueError) as err:
            sys.stderr.write(f"Warning: Skipping {f}: {err}\n")

    sys.stdout.write(f"Total functions: {total_funcs}\n")
    param_pct = (total_params_ann / total_params * 100) if total_params > 0 else 100.0
    sys.stdout.write(f"Parameters: {total_params_ann}/{total_params} ({param_pct:.1f}%)\n")
    ret_pct = (total_returns_ann / total_returns * 100) if total_returns > 0 else 100.0
    sys.stdout.write(f"Returns: {total_returns_ann}/{total_returns} ({ret_pct:.1f}%)\n")

    if all_unannotated:
        rows: List[tuple[str, int, str, str]] = []
        for entry in all_unannotated:
            path_line, _, func_name = entry.rpartition(" ")
            fpath_s, _, ln_s = path_line.rpartition(":")
            ln = int(ln_s) if ln_s.isdigit() else 0
            rows.append((fpath_s or entry, ln, "", func_name))
        root_dir = target_path if target_path.is_dir() else target_path.parent
        sys.stdout.write("\n" + format_keyed_findings(rows, root=root_dir, item_label="UNANNOTATED", intern_min_len=999) + "\n")

    return 0


if __name__ == "__main__":
    sys.exit(main())
