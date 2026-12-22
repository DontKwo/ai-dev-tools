"""Python duplicate, dead-file, circular-import, platform, and UI AST helpers."""

import ast
from collections import defaultdict, deque
import hashlib
from pathlib import Path
import re

from adt.linter.catalog import (
    ALLOWED_SHORT_VARS,
    CALC_NAME_KEYWORDS,
    CSS_COLOR_VALUE_RE,
    DIALOG_BASE_NAMES,
    HALLUCINATED_IMPORTS,
    HARDCODED_PATH_RE,
    HEX_COLOR_RE,
    OS_SPECIFIC_RE,
    PLATFORM_NAME_KEYWORDS,
    SPINBOX_EXEMPT_FILES,
    SPINBOX_MAX_DECIMALS,
    TOOLTIP_TARGET_CLASSES,
    VAGUE_VAR_NAMES,
)
from adt.linter.prompt_patterns import HEAVY_STARTUP_MODULES, LAZY_LOADER_PREFIXES
from adt.linter.rules_core import check_noqa_in_file, suppressed


def _has_noqa(text: str, code: int, suffix: str = "") -> bool:
    return any(suppressed(ln, code, suffix=suffix) for ln in text.splitlines())


def _check_noqa_in_file(fpath: Path, lineno: int, code: int) -> bool:
    return check_noqa_in_file(fpath, lineno, code)


def _is_type_checking_test(test: ast.AST) -> bool:
    if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
        return True
    return isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"



def extract_function_bodies(source: str, tree: ast.AST | None = None) -> dict:
    if tree is None:
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return {}

    functions: dict[str, list[tuple[str, int, bool]]] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            seg = ast.get_source_segment(source, node)
            if not seg:
                continue
            raw_lines = seg.splitlines()
            code_lines = [
                ln.split("#", 1)[0].strip()
                for ln in raw_lines
                if ln.strip() and not ln.strip().startswith("#")
            ]
            # Ignore trivial setup/teardown/short helpers under 5 meaningful lines
            if len([ln for ln in code_lines if ln]) < 5:
                continue
            normalized = " ".join(code_lines)
            func_hash = hashlib.md5(normalized.encode("utf-8", errors="ignore")).hexdigest()
            is_sup = any(suppressed(ln, 20, suffix=".py") for ln in raw_lines)
            functions.setdefault(func_hash, []).append((node.name, node.lineno, is_sup))
    return functions


def detect_duplicate_code(all_files_funcs: dict[Path, dict], violations: list[tuple[Path, int, int]]) -> None:
    hash_to_occurrences = defaultdict(list)
    for fpath, funcs in all_files_funcs.items():
        if "templates" in fpath.parts:
            continue
        suf = fpath.suffix.lower()
        for func_hash, cached_items in funcs.items():
            items_list = cached_items if isinstance(cached_items, list) else [cached_items]
            for fn_record in items_list:
                fname, lineno, body_or_sup = fn_record
                is_sup = body_or_sup if isinstance(body_or_sup, bool) else _has_noqa(str(body_or_sup), 20, suffix=suf)
                hash_to_occurrences[func_hash].append((fpath, fname, lineno, is_sup))

    for occurrences in hash_to_occurrences.values():
        if len(occurrences) >= 2:
            for fpath, _fname, lineno, is_sup in occurrences:
                if not is_sup:
                    violations.append((fpath, lineno, 20))




def _module_dotted_path(fpath: Path, root: Path) -> str:
    try:
        rel = fpath.relative_to(root)
    except ValueError:
        rel = Path(fpath.name)
    parts = list(rel.with_suffix("").parts)
    if parts and parts[0] == "src":
        parts = parts[1:]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)



def detect_unused_code(files: list[Path], violations: list[tuple[Path, int, int]]) -> None:
    try:
        import vulture  # noqa: 13, 22
    except ImportError:
        return

    py_files: list[str] = []
    for f in files:
        if f.suffix != ".py":
            continue
        try:
            src = f.read_text(encoding="utf-8")
            ast.parse(src)
        except (OSError, UnicodeDecodeError, SyntaxError):
            continue
        py_files.append(str(f))
    if not py_files:
        return

    try:
        v = vulture.Vulture()
        v.scavenge(py_files)
        for unused_sym in v.get_unused_code(min_confidence=90):
            fpath = Path(unused_sym.filename)
            lineno = unused_sym.first_lineno
            if not _check_noqa_in_file(fpath, lineno, 21):
                violations.append((fpath, lineno, 21))
    except Exception:
        return




def _type_checking_guarded_ids(tree: ast.AST) -> set[int]:
    guarded = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and _is_type_checking_test(node.test):
            for sub in node.body:
                for inner in ast.walk(sub):
                    guarded.add(id(inner))
    return guarded


def _resolve_relative_import_base(fpath: Path, dotted: str, level: int) -> str:
    pkg_parts = dotted.split(".") if dotted else []
    if fpath.name != "__init__.py" and pkg_parts:
        pkg_parts = pkg_parts[:-1]
    trim = max(0, level - 1)
    if trim > len(pkg_parts):
        return ""
    if trim > 0:
        pkg_parts = pkg_parts[: len(pkg_parts) - trim]
    return ".".join(pkg_parts)


def detect_module_graph_issues(files: list[Path], root: Path, violations: list[tuple[Path, int, int]]) -> None:
    py_files = [f for f in files if f.suffix == ".py"]
    if len(py_files) < 2:
        return

    module_paths = {f: _module_dotted_path(f, root) for f in py_files}
    path_by_dotted = {dotted: f for f, dotted in module_paths.items()}
    imports_by_file = {}
    all_imported_names = set()

    for f in py_files:
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError, OSError):
            imports_by_file[f] = set()
            continue
        names = set()
        guarded_ids = _type_checking_guarded_ids(tree)
        file_dotted = module_paths[f]
        for node in ast.walk(tree):
            if id(node) in guarded_ids:
                continue
            if isinstance(node, ast.Import):
                for alias in node.names:
                    names.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    base_pkg = _resolve_relative_import_base(f, file_dotted, node.level)
                    mod_name = f"{base_pkg}.{node.module}" if (base_pkg and node.module) else (node.module or base_pkg)
                else:
                    mod_name = node.module or ""
                if mod_name:
                    names.add(mod_name)
                    for alias in node.names:
                        names.add(f"{mod_name}.{alias.name}")
                elif node.level > 0:
                    for alias in node.names:
                        names.add(alias.name)
        imports_by_file[f] = names
        all_imported_names.update(names)

    # Pre-index imported name prefixes for O(1) lookup per module
    imported_prefixes: set[str] = set()
    for mod in all_imported_names:
        parts = mod.split(".")
        for end in range(1, len(parts) + 1):
            imported_prefixes.add(".".join(parts[:end]))

    graph = defaultdict(set)
    for f, names in imports_by_file.items():
        for mod in names:
            target = path_by_dotted.get(mod)
            if target is None and "." in mod:
                parts = mod.split(".")
                for end in range(len(parts) - 1, 0, -1):
                    cand = path_by_dotted.get(".".join(parts[:end]))
                    if cand is not None and cand is not f:
                        target = cand
                        break
            if target is not None and target is not f:
                graph[f].add(target)

    for f, dotted in module_paths.items():
        if f.name in ("__init__.py", "__main__.py", "main.py"):
            continue
        if f.name.startswith("test_") or f.name.endswith("_test.py"):
            continue
        if f.parent.name == "scripts":
            continue
        used = dotted in imported_prefixes
        if not used and not _check_noqa_in_file(f, 1, 29):
            violations.append((f, 1, 29))

    cyclic_files: set[Path] = set()
    visited: set[Path] = set()

    def dfs(node: Path, path_stack: list[Path], pos_by_node: dict[Path, int]) -> None:
        visited.add(node)
        pos_by_node[node] = len(path_stack)
        path_stack.append(node)
        for neighbor in graph.get(node, ()):
            if neighbor not in visited:
                dfs(neighbor, path_stack, pos_by_node)
            elif neighbor in pos_by_node:
                idx = pos_by_node[neighbor]
                cyclic_files.update(path_stack[idx:])
        path_stack.pop()
        pos_by_node.pop(node, None)

    for start in graph:
        if start not in visited:
            dfs(start, [], {})

    for f in cyclic_files:
        if not _check_noqa_in_file(f, 1, 30):
            violations.append((f, 1, 30))




def _base_name(node: ast.AST | None) -> str | None:
    while isinstance(node, ast.Subscript):
        node = node.value
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _call_target_name(func_attr: ast.Attribute) -> str | None:
    value = func_attr.value
    if isinstance(value, ast.Attribute):
        return value.attr
    if isinstance(value, ast.Name):
        return value.id
    return None


def scan_dialog_label_selectability(
    path: Path,
    source: str,
    lines: list[str],
    violations: list[tuple[Path, int, int]],
    tree: ast.AST | None = None,
) -> None:
    if tree is None:
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        if not any(_base_name(base) in DIALOG_BASE_NAMES for base in node.bases):
            continue
        wordwrap_targets = {}
        selectable_targets = set()
        for sub in ast.walk(node):
            if not (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute)):
                continue
            target = _call_target_name(sub.func)
            if target is None:
                continue
            if sub.func.attr == "setWordWrap" and sub.args and isinstance(sub.args[0], ast.Constant) and sub.args[0].value is True:
                wordwrap_targets.setdefault(target, sub.lineno)
            elif sub.func.attr == "setTextInteractionFlags":
                selectable_targets.add(target)
        for target, lineno in wordwrap_targets.items():
            if target in selectable_targets:
                continue
            line = lines[lineno - 1] if lineno - 1 < len(lines) else ""
            if not suppressed(line, 33):
                violations.append((path, lineno, 33))


def _assign_target_name(target: ast.AST) -> str | None:
    if isinstance(target, ast.Name):
        return target.id
    if isinstance(target, ast.Attribute):
        return target.attr
    return None


def scan_missing_tooltips(
    path: Path,
    source: str,
    lines: list[str],
    violations: list[tuple[Path, int, int]],
    tree: ast.AST | None = None,
) -> None:
    if tree is None:
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        widget_targets = {}
        tooltipped_targets = set()
        for sub in ast.walk(node):
            if isinstance(sub, ast.Assign) and isinstance(sub.value, ast.Call):
                func = sub.value.func
                class_name = func.id if isinstance(func, ast.Name) else (func.attr if isinstance(func, ast.Attribute) else None)
                if class_name in TOOLTIP_TARGET_CLASSES:
                    for t in sub.targets:
                        name = _assign_target_name(t)
                        if name:
                            widget_targets.setdefault(name, sub.value.lineno)
            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) and sub.func.attr == "setToolTip":
                target_name = _call_target_name(sub.func)
                if target_name:
                    tooltipped_targets.add(target_name)
        for name, lineno in widget_targets.items():
            if name in tooltipped_targets:
                continue
            line = lines[lineno - 1] if lineno - 1 < len(lines) else ""
            if not suppressed(line, 35):
                violations.append((path, lineno, 35))


def _function_is_platform_scoped(func: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    if any(keyword in func.name.lower() for keyword in PLATFORM_NAME_KEYWORDS):
        return True
    return any(isinstance(sub, ast.Attribute) and sub.attr == "platform" for sub in ast.walk(func))


def _is_platform_if_guard(node: ast.If) -> bool:
    for sub in ast.walk(node.test):
        if isinstance(sub, ast.Attribute) and sub.attr in ("platform", "system"):
            return True
        if isinstance(sub, ast.Attribute) and sub.attr == "name" and isinstance(sub.value, ast.Name) and sub.value.id == "os":
            return True
    return False


def scan_os_specific_code(
    path: Path,
    source: str,
    lines: list[str],
    violations: list[tuple[Path, int, int]],
    tree: ast.AST | None = None,
) -> None:
    if path.name in (
        "ai_linter.py",
        "linter_catalog.py",
        "linter_python_ast.py",
        "linter_cache.py",
        "polyglot_rules.py",
        "linter_rules_core.py",
        "check_dependencies.py",
    ):
        return
    if tree is None:
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return

    guarded_lines: set[int] = set()
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            child.parent = node
        if isinstance(node, ast.If) and _is_platform_if_guard(node):
            for stmt in node.body:
                s_start = getattr(stmt, "lineno", 0)
                s_end = getattr(stmt, "end_lineno", s_start)
                if s_start:
                    guarded_lines.update(range(s_start, s_end + 1))

    innermost = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            start, end = node.lineno, getattr(node, "end_lineno", node.lineno)
            size = end - start
            for lineno in range(start, min(end, len(lines)) + 1):
                current = innermost.get(lineno)
                if current is None or size < current[0]:
                    innermost[lineno] = (size, node)

    exempt_cache = {}
    for lineno, line in enumerate(lines, 1):
        if lineno in guarded_lines or line.lstrip().startswith("#"):
            continue
        if not OS_SPECIFIC_RE.search(line) or suppressed(line, 32, suffix=".py"):
            continue
        exempt = False
        cursor = innermost.get(lineno, (0, None))[1]
        while cursor is not None:
            if isinstance(cursor, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if id(cursor) not in exempt_cache:
                    exempt_cache[id(cursor)] = _function_is_platform_scoped(cursor)
                if exempt_cache[id(cursor)]:
                    exempt = True
                    break
            cursor = getattr(cursor, "parent", None)
        if not exempt:
            violations.append((path, lineno, 32))


def _is_string_literal(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return True
    return isinstance(node, ast.JoinedStr)


def _is_docstring_or_dunder(node: ast.AST) -> bool:
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
        return True
    if isinstance(node, ast.Assign):
        for t in node.targets:
            if isinstance(t, ast.Name) and t.id.startswith("__") and t.id.endswith("__"):
                return True
    return False


def scan_silent_fallback_passthrough(path: Path, lines: list[str], violations: list[tuple[Path, int, int]]) -> None:
    path_lower = str(path).lower()
    if not any(k in path_lower for k in ("domain", "service", "scaling", "transform", "convert")):
        return
    for idx, line in enumerate(lines, 1):
        clean = line.split("//")[0].split("#")[0].strip()
        if re.search(r"return\s*\{\s*formattedText:\s*\w+\.raw\s*\}|return\s+\w+\.raw\b", clean):
            prev_context = "\n".join(lines[max(0, idx - 12):idx])
            if re.search(r"!\w+\.quantity|!\w+\.unit", prev_context):
                if "parse" not in prev_context:
                    violations.append((path, idx, 82))
