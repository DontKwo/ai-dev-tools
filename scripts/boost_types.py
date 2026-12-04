#!/usr/bin/env python3
"""Type Annotation Booster.
Analyzes unannotated Python functions (Rule 11) and safely infers type annotations
from default values, return expressions, and control flow.
"""
import ast
import argparse
import io
import os
import sys
import tokenize
from pathlib import Path
from typing import NamedTuple

IGNORED_BOOST_DIRS = {".git", ".venv", "venv", "__pycache__", "build", "dist", ".pytest_cache", ".ruff_cache"}
MAX_BOOST_FILE_BYTES = 5 * 1024 * 1024


class InferredFunction(NamedTuple):
    file_path: Path
    line_number: int
    name: str
    original_sig: str
    boosted_sig: str
    params_inferred: int
    return_inferred: bool


def infer_literal_type(node: ast.AST) -> str | None:
    """Infer type name from an AST constant or literal container."""
    if isinstance(node, ast.Constant):
        const_value = node.value
        if isinstance(const_value, bool):
            return "bool"
        if isinstance(const_value, int):
            return "int"
        if isinstance(const_value, float):
            return "float"
        if isinstance(const_value, str):
            return "str"
        if isinstance(const_value, bytes):
            return "bytes"
        if const_value is None:
            return "None"
    elif isinstance(node, ast.List):
        return "list"
    elif isinstance(node, ast.Dict):
        return "dict"
    elif isinstance(node, ast.Set):
        return "set"
    elif isinstance(node, ast.Tuple):
        return "tuple"
    return None


def collect_return_types(fn_node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str | None]:
    """Collect return types from all top-level return statements in the function."""
    returns: list[str | None] = []

    class ReturnVisitor(ast.NodeVisitor):
        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            return None

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
            return None

        def visit_ClassDef(self, node: ast.ClassDef) -> None:
            return None

        def visit_Return(self, node: ast.Return) -> None:
            if node.value is None:
                returns.append("None")
            else:
                returns.append(infer_literal_type(node.value))

    visitor = ReturnVisitor()
    for stmt in fn_node.body:
        visitor.visit(stmt)
    return returns


def infer_return_annotation(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef, fallback_any: bool = False
) -> str | None:
    """Infer the return type annotation string for a function."""
    if fn_node.returns is not None:
        return None

    returns = collect_return_types(fn_node)
    if not returns or all(ret_type == "None" for ret_type in returns):
        return "None"

    non_none_returns = [ret_type for ret_type in returns if ret_type != "None"]
    has_none = "None" in returns
    unique_types = set(non_none_returns)
    if len(unique_types) == 1 and None not in unique_types:
        t = non_none_returns[0]
        return f"{t} | None" if has_none else t

    return "Any" if fallback_any else None


def find_signature_bounds(lines: list[str], start_lineno: int) -> int:
    """Find the 1-indexed line number where the function signature ends (colon)."""
    snippet = "".join(lines[start_lineno - 1 :])
    paren_depth = 0
    seen_open_paren = False
    try:
        for tok in tokenize.generate_tokens(io.StringIO(snippet).readline):
            if tok.type == tokenize.OP:
                if tok.string == "(":
                    paren_depth += 1
                    seen_open_paren = True
                elif tok.string == ")":
                    paren_depth -= 1
                elif tok.string == ":" and seen_open_paren and paren_depth == 0:
                    return start_lineno + tok.start[0] - 1
    except (tokenize.TokenError, IndentationError):
        return start_lineno
    return start_lineno


def _format_positional_arg(
    arg: ast.arg,
    default_node: ast.AST | None,
    fallback_any: bool,
) -> tuple[str, int]:
    arg_name = arg.arg
    if arg_name in ("self", "cls") and arg.annotation is None and default_node is None:
        return arg_name, 0

    default_val = ast.unparse(default_node) if default_node is not None else None
    if arg.annotation is not None:
        ann_str = ast.unparse(arg.annotation)
        if default_val is not None:
            return f"{arg_name}: {ann_str} = {default_val}", 0
        return f"{arg_name}: {ann_str}", 0

    inferred: str | None = None
    if default_node is not None:
        inferred = infer_literal_type(default_node)
        if inferred == "None":
            inferred = "Any | None" if fallback_any else None
    if not inferred and fallback_any:
        inferred = "Any"

    if inferred:
        if default_val is not None:
            return f"{arg_name}: {inferred} = {default_val}", 1
        return f"{arg_name}: {inferred}", 1
    if default_val is not None:
        return f"{arg_name}={default_val}", 0
    return arg_name, 0


def boost_function_signature(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
    lines: list[str],
    fallback_any: bool = False,
) -> tuple[str, str, int, bool] | None:
    """Analyze a function definition and return (original_sig, new_sig, params_changed, return_changed)."""
    sig_end_lineno = find_signature_bounds(lines, fn_node.lineno)
    orig_lines = lines[fn_node.lineno - 1 : sig_end_lineno]
    orig_sig = "".join(orig_lines).rstrip()

    args = fn_node.args
    combined_pos = list(args.posonlyargs) + list(args.args)
    defaults_offset = len(combined_pos) - len(args.defaults)
    params_changed = 0
    new_args_list: list[str] = []

    for i, arg in enumerate(combined_pos):
        default_node = args.defaults[i - defaults_offset] if i >= defaults_offset else None
        formatted, changed = _format_positional_arg(arg, default_node, fallback_any)
        params_changed += changed
        new_args_list.append(formatted)
        if args.posonlyargs and i == len(args.posonlyargs) - 1:
            new_args_list.append("/")

    if args.vararg:
        if args.vararg.annotation:
            new_args_list.append(f"*{args.vararg.arg}: {ast.unparse(args.vararg.annotation)}")
        elif fallback_any:
            new_args_list.append(f"*{args.vararg.arg}: Any")
            params_changed += 1
        else:
            new_args_list.append(f"*{args.vararg.arg}")
    elif args.kwonlyargs:
        new_args_list.append("*")

    for kwarg, default_node in zip(args.kwonlyargs, args.kw_defaults):
        formatted, changed = _format_positional_arg(kwarg, default_node, fallback_any)
        params_changed += changed
        new_args_list.append(formatted)

    if args.kwarg:
        if args.kwarg.annotation:
            new_args_list.append(f"**{args.kwarg.arg}: {ast.unparse(args.kwarg.annotation)}")
        elif fallback_any:
            new_args_list.append(f"**{args.kwarg.arg}: Any")
            params_changed += 1
        else:
            new_args_list.append(f"**{args.kwarg.arg}")

    return_changed = False
    ret_annotation = None
    if fn_node.returns is not None:
        ret_annotation = ast.unparse(fn_node.returns)
    else:
        inferred_ret = infer_return_annotation(fn_node, fallback_any=fallback_any)
        if inferred_ret:
            ret_annotation = inferred_ret
            return_changed = True

    if params_changed == 0 and not return_changed:
        return None

    prefix = "async def " if isinstance(fn_node, ast.AsyncFunctionDef) else "def "
    indent = " " * fn_node.col_offset
    args_str = ", ".join(new_args_list)
    ret_str = f" -> {ret_annotation}" if ret_annotation else ""
    boosted_sig = f"{indent}{prefix}{fn_node.name}({args_str}){ret_str}:"

    return orig_sig, boosted_sig, params_changed, return_changed


def _has_any_import(tree: ast.AST) -> bool:
    for node in getattr(tree, "body", []):
        if isinstance(node, ast.ImportFrom) and node.module == "typing":
            if any(al.name in ("Any", "*") for al in node.names):
                return True
        elif isinstance(node, ast.Import):
            if any(al.name == "typing" for al in node.names):
                return True
    return False


def _find_import_insert_index(lines: list[str], tree: ast.AST) -> int:
    insert_idx = 0
    for node in getattr(tree, "body", []):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            insert_idx = getattr(node, "end_lineno", node.lineno)
        elif isinstance(node, ast.ImportFrom) and node.module == "__future__":
            insert_idx = getattr(node, "end_lineno", node.lineno)
        else:
            break
    if insert_idx == 0:
        for idx, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("#!") or "coding:" in stripped:
                insert_idx = idx + 1
            else:
                break
    return insert_idx


def boost_file(
    file_path: Path,
    fix: bool = False,
    fallback_any: bool = False,
) -> tuple[int, list[InferredFunction]]:
    """Scan and optionally boost type annotations in a file."""
    try:
        if file_path.is_symlink() or not file_path.is_file():
            return 0, []
        if file_path.stat().st_size > MAX_BOOST_FILE_BYTES:
            return 0, []
        with open(file_path, "rb") as fh:
            if b"\x00" in fh.read(1024):
                return 0, []
        content = file_path.read_text(encoding="utf-8")
        tree = ast.parse(content, filename=str(file_path))
    except (SyntaxError, UnicodeDecodeError, OSError):
        return 0, []

    lines = content.splitlines(keepends=True)
    inferred_list: list[InferredFunction] = []

    functions: list[ast.FunctionDef | ast.AsyncFunctionDef] = [
        node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    functions.sort(key=lambda fn: fn.lineno, reverse=True)

    uses_any = False
    for fn in functions:
        boost_res = boost_function_signature(fn, lines, fallback_any=fallback_any)
        if not boost_res:
            continue

        orig_sig, boosted_sig, p_count, r_changed = boost_res
        if "Any" in boosted_sig:
            uses_any = True

        inferred_list.append(
            InferredFunction(
                file_path=file_path,
                line_number=fn.lineno,
                name=fn.name,
                original_sig=orig_sig.strip(),
                boosted_sig=boosted_sig.strip(),
                params_inferred=p_count,
                return_inferred=r_changed,
            )
        )

        if fix:
            sig_end = find_signature_bounds(lines, fn.lineno)
            ending = "\n" if lines[fn.lineno - 1].endswith("\n") else ""
            lines[fn.lineno - 1 : sig_end] = [boosted_sig + ending]

    if fix and inferred_list:
        if uses_any and not _has_any_import(tree):
            insert_idx = _find_import_insert_index(lines, tree)
            lines.insert(insert_idx, "from typing import Any\n")

        new_content = "".join(lines)
        try:
            ast.parse(new_content, filename=str(file_path))
        except SyntaxError as err:
            sys.stderr.write(f"Error: AST validation failed after boosting {file_path}: {err}\n")
            return 0, []

        file_path.write_text(new_content, encoding="utf-8")

    return len(inferred_list), inferred_list


def _collect_python_files(target: Path) -> list[Path]:
    if target.is_file():
        return [target] if target.suffix == ".py" and not target.is_symlink() else []
    if not target.is_dir():
        return []
    collected: list[Path] = []
    for cur_root, dirs, filenames in os.walk(target, followlinks=False):
        cur_path = Path(cur_root)
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_BOOST_DIRS and not (cur_path / d).is_symlink())
        for fname in sorted(filenames):
            if not fname.endswith(".py"):
                continue
            cand = cur_path / fname
            if not cand.is_symlink() and cand.is_file():
                collected.append(cand)
    return collected


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Type Annotation Booster (Deterministic Safe AST Type Engine)"
    )
    parser.add_argument(
        "target",
        nargs="?",
        default=".",
        help="Target file or directory to boost (default: current directory)",
    )
    parser.add_argument(
        "--fix",
        action="store_true",
        help="Apply boosted type annotations in-place (verifies AST before saving)",
    )
    parser.add_argument(
        "--fallback-any",
        action="store_true",
        help="Annotate uninferrable parameters with Any (and ensure from typing import Any)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit with code 1 if unannotated functions can be boosted",
    )

    args = parser.parse_args()
    target_path = Path(args.target).resolve()

    if not target_path.exists():
        sys.stderr.write(f"Error: Target path does not exist: {target_path}\n")
        return 1

    py_files = _collect_python_files(target_path)
    sys.stdout.write(f"Scanning {len(py_files)} Python file(s) for type annotation improvements...\n\n")

    total_boosted = 0
    total_files_changed = 0

    for pf in py_files:
        count, items = boost_file(pf, fix=args.fix, fallback_any=args.fallback_any)
        if items:
            total_boosted += count
            sys.stdout.write(f"File: {pf}\n")
            for item in items:
                sys.stdout.write(f"  Line {item.line_number}: def {item.name}()\n")
                sys.stdout.write(f"    - Original: {item.original_sig}\n")
                sys.stdout.write(f"    + Boosted:  {item.boosted_sig}\n")
            if args.fix:
                total_files_changed += 1
                sys.stdout.write("    [APPLIED] Updated file safely.\n")
            sys.stdout.write("\n")

    sys.stdout.write("Summary:\n")
    sys.stdout.write(f"  Functions boostable: {total_boosted}\n")
    if args.fix:
        sys.stdout.write(f"  Files safely updated: {total_files_changed}\n")

    if args.check and total_boosted > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
