"""Python AST checks, cross-file graph analysis, and duplicate code detection."""

import ast
from collections import defaultdict, deque
import hashlib
from pathlib import Path
import re

from scripts.custom_linter import CustomLinterConfig
from scripts.linter_catalog import (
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
from scripts.linter_prompt_patterns import HEAVY_STARTUP_MODULES, LAZY_LOADER_PREFIXES
from scripts.linter_rules_core import check_noqa_in_file, suppressed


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


def _has_noqa(text: str, code: int, suffix: str = "") -> bool:
    return any(suppressed(ln, code, suffix=suffix) for ln in text.splitlines())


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


def _check_noqa_in_file(fpath: Path, lineno: int, code: int) -> bool:
    return check_noqa_in_file(fpath, lineno, code)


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


def _is_type_checking_test(test: ast.AST) -> bool:
    if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
        return True
    return isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"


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


def _check_ast_import_from(node: ast.ImportFrom, path: Path, line: str, lines: list[str], violations: list[tuple[Path, int, int]]) -> None:
    if path.name not in SPINBOX_EXEMPT_FILES:
        if any(alias.name in ("QSpinBox", "QDoubleSpinBox") for alias in node.names):
            if not suppressed(line, 31):
                violations.append((path, node.lineno, 31))
    if node.module in HALLUCINATED_IMPORTS:
        for alias in node.names:
            if alias.name in HALLUCINATED_IMPORTS[node.module]:
                if not suppressed(line, 100):
                    violations.append((path, node.lineno, 100))


def _walk_without_nested_defs(root_node: ast.AST) -> list[ast.AST]:
    collected: list[ast.AST] = []
    queue = deque(ast.iter_child_nodes(root_node))
    while queue:
        current = queue.popleft()
        collected.append(current)
        if not isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            queue.extend(ast.iter_child_nodes(current))
    return collected


def _is_stub_stmt(stmt: ast.stmt) -> bool:
    if isinstance(stmt, ast.Pass):
        return True
    return isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and stmt.value.value is Ellipsis


def _is_docstring_stmt(stmt: ast.stmt) -> bool:
    return isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str)


def _has_abstractmethod_decorator(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for dec in node.decorator_list:
        name = dec.id if isinstance(dec, ast.Name) else (dec.attr if isinstance(dec, ast.Attribute) else "")
        if name in ("abstractmethod", "overload"):
            return True
    return False


def _is_mutable_default_node(default: ast.AST | None) -> bool:
    if default is None:
        return False
    if isinstance(default, (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)):
        return True
    if isinstance(default, ast.Call):
        fn_name = _base_name(default.func)
        return fn_name in ("list", "dict", "set", "bytearray", "deque", "defaultdict")
    return False


def _check_ast_except_handler(node: ast.ExceptHandler, path: Path, line: str, lines: list[str], violations: list[tuple[Path, int, int]]) -> None:
    if node.type is None and not suppressed(line, 9):
        violations.append((path, node.lineno, 9))
    pass_line = lines[node.body[0].lineno - 1] if node.body and node.body[0].lineno - 1 < len(lines) else ""
    if len(node.body) == 1 and _is_stub_stmt(node.body[0]) and not suppressed(line, 10) and not suppressed(pass_line, 10):
        violations.append((path, node.lineno, 10))
    for stmt in _walk_without_nested_defs(node):
        if isinstance(stmt, ast.Raise) and stmt.exc is not None and stmt.cause is None:
            if isinstance(stmt.exc, ast.Call):
                raise_line = lines[stmt.lineno - 1] if stmt.lineno - 1 < len(lines) else ""
                if not suppressed(raise_line, 27):
                    violations.append((path, stmt.lineno, 27))


def _check_python_test_assertions(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    path: Path,
    line: str,
    violations: list[tuple[Path, int, int]],
) -> None:
    has_verification = False
    for sub in ast.walk(node):
        if isinstance(sub, ast.Assert):
            if not (isinstance(sub.test, ast.Constant) and sub.test.value is True):
                has_verification = True
                break
        elif isinstance(sub, ast.Call):
            if isinstance(sub.func, ast.Attribute):
                attr = sub.func.attr
                if attr.startswith(("assert", "fail")) or attr in ("raises", "warns"):
                    has_verification = True
                    break
            elif isinstance(sub.func, ast.Name):
                if sub.func.id.startswith(("assert", "_assert", "verify")) or sub.func.id == "fail":
                    has_verification = True
                    break
    if not has_verification and not suppressed(line, 114):
        violations.append((path, node.lineno, 114))


def _check_ast_function_def(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    path: Path,
    line: str,
    lines: list[str],
    violations: list[tuple[Path, int, int]],
    is_protocol_method: bool = False,
) -> None:
    is_pyi = path.suffix == ".pyi"
    exempt_stub = is_pyi or is_protocol_method or _has_abstractmethod_decorator(node)
    body = node.body
    is_empty_stub = False
    if len(body) == 1 and _is_stub_stmt(body[0]):
        is_empty_stub = True
    elif len(body) == 2 and _is_docstring_stmt(body[0]) and _is_stub_stmt(body[1]):
        is_empty_stub = True

    if is_empty_stub and not exempt_stub:
        stub_line = lines[body[-1].lineno - 1] if body[-1].lineno - 1 < len(lines) else ""
        if not suppressed(line, 10) and not suppressed(stub_line, 10):
            violations.append((path, node.lineno, 10))

    is_test_func = node.name.startswith("test_") and ("test" in path.name.lower() or "tests" in path.parts)
    if is_test_func:
        if is_empty_stub and not suppressed(line, 96):
            violations.append((path, node.lineno, 96))
        elif not is_empty_stub:
            _check_python_test_assertions(node, path, line, violations)

    all_params = list(node.args.posonlyargs) + list(node.args.args) + list(node.args.kwonlyargs)
    if node.args.vararg is not None:
        all_params.append(node.args.vararg)
    if node.args.kwarg is not None:
        all_params.append(node.args.kwarg)
    sig_end_line = body[0].lineno - 1 if body else node.lineno
    sig_lines = lines[max(0, node.lineno - 1) : max(node.lineno, sig_end_line)]
    sig_suppressed_11 = any(suppressed(sig_ln, 11) for sig_ln in sig_lines)
    sig_suppressed_14 = any(suppressed(sig_ln, 14) for sig_ln in sig_lines)
    missing = any(param_arg.annotation is None for param_arg in all_params if param_arg.arg not in ("self", "cls"))
    if node.returns is None:
        missing = True
    if missing and not sig_suppressed_11:
        violations.append((path, node.lineno, 11))

    for default in list(node.args.defaults) + list(node.args.kw_defaults):
        if _is_mutable_default_node(default) and not sig_suppressed_14:
            violations.append((path, node.lineno, 14))

    docstring = ast.get_docstring(node)
    if docstring and docstring.count("\n") > 6 and not suppressed(line, 18):
        violations.append((path, node.lineno, 18))
    if docstring and len(node.body) <= 5:
        if re.search(r"\b(Args|Parameters|Returns|Raises):\s*\n", docstring) and not suppressed(line, 40):
            violations.append((path, node.lineno, 40))

    for sub in _walk_without_nested_defs(node):
        if isinstance(sub, (ast.Import, ast.ImportFrom)):
            is_lazy_loader = node.name.startswith(LAZY_LOADER_PREFIXES)
            imported_roots = (
                {al.name.split(".", 1)[0] for al in sub.names}
                if isinstance(sub, ast.Import)
                else ({sub.module.split(".", 1)[0]} if sub.module else set())
            )
            if is_lazy_loader and (imported_roots & HEAVY_STARTUP_MODULES):
                continue
            subline = lines[sub.lineno - 1] if sub.lineno - 1 < len(lines) else ""
            if not suppressed(subline, 13):
                violations.append((path, sub.lineno, 13))


def _check_ast_return(node: ast.Return, path: Path, line: str, lines: list[str], violations: list[tuple[Path, int, int]]) -> None:
    if isinstance(node.value, ast.BinOp):
        bin_ops = [sub for sub in ast.walk(node.value) if isinstance(sub, ast.BinOp)]
        is_path_join = any(
            isinstance(op.op, ast.Div) and isinstance(op.right, ast.Constant) and isinstance(op.right.value, str)
            for op in bin_ops
        )
        if not is_path_join and len(bin_ops) >= 4 and not suppressed(line, 39):
            violations.append((path, node.lineno, 39))


def _check_ast_comprehension(node: ast.AST, path: Path, line: str, lines: list[str], violations: list[tuple[Path, int, int]]) -> None:
    has_walrus = any(isinstance(sub, ast.NamedExpr) for sub in ast.walk(node))
    gens = getattr(node, "generators", [])
    has_multi_if = any(len(gen.ifs) > 1 for gen in gens)
    has_deep_gens = len(gens) >= 3
    comp_types = (ast.ListComp, ast.SetComp, ast.DictComp)
    has_nested_comp = isinstance(node, comp_types) and any(
        isinstance(sub, comp_types) and sub is not node for sub in ast.walk(node)
    )
    if (has_walrus or has_multi_if or has_deep_gens or has_nested_comp) and not suppressed(line, 42):
        violations.append((path, node.lineno, 42))


def _check_ast_assign(node: ast.Assign, path: Path, line: str, lines: list[str], violations: list[tuple[Path, int, int]]) -> None:
    if getattr(node, "end_lineno", node.lineno) > node.lineno and isinstance(node.value, ast.BinOp):
        bin_ops = [sub for sub in ast.walk(node.value) if isinstance(sub, ast.BinOp)]
        is_path_join = any(
            isinstance(op.op, ast.Div) and isinstance(op.right, ast.Constant) and isinstance(op.right.value, str)
            for op in bin_ops
        )
        has_math = any(isinstance(op.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)) for op in bin_ops)
        if has_math and not is_path_join:
            raw_chunk = " ".join(lines[node.lineno - 1 : node.end_lineno])
            compact_chunk = " ".join(raw_chunk.split())
            if len(compact_chunk) <= 140 and not suppressed(line, 44):
                violations.append((path, node.lineno, 44))


def _check_ast_class_def(node: ast.ClassDef, path: Path, line: str, tree: ast.AST, lines: list[str], violations: list[tuple[Path, int, int]]) -> None:
    cls_doc = ast.get_docstring(node)
    if cls_doc and cls_doc.count("\n") > 6 and not suppressed(line, 18):
        violations.append((path, node.lineno, 18))
    has_abc = any(_base_name(base_node) in ("ABC", "ABCMeta") for base_node in node.bases)
    has_abc = has_abc or any(kw.arg == "metaclass" and _base_name(kw.value) in ("ABC", "ABCMeta") for kw in node.keywords)
    if has_abc:
        has_calc = any(
            isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef))
            and (sub.name.startswith("calc_") or any(kw in sub.name.lower() for kw in CALC_NAME_KEYWORDS))
            for sub in ast.iter_child_nodes(tree)
        )
        if has_calc and not suppressed(line, 45):
            violations.append((path, node.lineno, 45))


def _check_ast_compare(node: ast.Compare, path: Path, line: str, lines: list[str], violations: list[tuple[Path, int, int]]) -> None:
    yoda_none = isinstance(node.left, ast.Constant) and node.left.value is None and node.ops and isinstance(node.ops[0], (ast.Eq, ast.NotEq))
    if yoda_none and not suppressed(line, 15):
        violations.append((path, node.lineno, 15))
        return
    for op, comparator in zip(node.ops, node.comparators):
        if isinstance(op, (ast.Eq, ast.NotEq)) and isinstance(comparator, ast.Constant) and comparator.value is None:
            if not suppressed(line, 15):
                violations.append((path, node.lineno, 15))


def _check_ast_name(
    node: ast.Name,
    path: Path,
    line: str,
    lines: list[str],
    violations: list[tuple[Path, int, int]],
    custom_cfg: CustomLinterConfig | None = None,
) -> None:
    if isinstance(node.ctx, ast.Store):
        var_name = node.id
        allowed_extra = custom_cfg.allowed_vars if custom_cfg else set()
        banned_extra = custom_cfg.banned_vars if custom_cfg else set()
        if var_name.lower() in banned_extra:
            if not suppressed(line, 38):
                violations.append((path, node.lineno, 38))
        elif (
            not (var_name.startswith("__") and var_name.endswith("__"))
            and var_name not in ALLOWED_SHORT_VARS
            and var_name not in allowed_extra
        ):
            if len(var_name) == 1 or var_name.lower() in VAGUE_VAR_NAMES:
                if not suppressed(line, 38):
                    violations.append((path, node.lineno, 38))


def _is_dynamic_sql_expr(expr: ast.AST, tainted_vars: set[str] | None = None) -> bool:
    if isinstance(expr, (ast.JoinedStr, ast.BinOp)):
        return True
    if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute) and expr.func.attr == "format":
        return True
    return isinstance(expr, ast.Name) and tainted_vars is not None and expr.id in tainted_vars


def _resolve_call_name(func: ast.AST, aliases: dict[str, str]) -> str:
    if isinstance(func, ast.Name):
        return aliases.get(func.id, func.id)
    if isinstance(func, ast.Attribute):
        if isinstance(func.value, ast.Name):
            base = aliases.get(func.value.id, func.value.id)
            return f"{base}.{func.attr}"
        if isinstance(func.value, ast.Attribute):
            parent = _resolve_call_name(func.value, aliases)
            if parent:
                return f"{parent}.{func.attr}"
    return ""


def _check_ast_call(
    node: ast.Call,
    path: Path,
    line: str,
    lines: list[str],
    violations: list[tuple[Path, int, int]],
    tainted_sql_vars: set[str] | None = None,
    imported_aliases: dict[str, str] | None = None,
) -> None:
    aliases = imported_aliases or {}
    if isinstance(node.func, ast.Attribute) and node.func.attr == "format":
        if isinstance(node.func.value, ast.Constant) and isinstance(node.func.value.value, str):
            if not suppressed(line, 16, suffix=".py"):
                violations.append((path, node.lineno, 16))
    if isinstance(node.func, ast.Attribute) and node.func.attr == "setToolTip":
        if node.args and _is_string_literal(node.args[0]) and not suppressed(line, 23, suffix=".py"):
            violations.append((path, node.lineno, 23))
    if isinstance(node.func, ast.Name) and node.func.id == "print" and not suppressed(line, 25, suffix=".py"):
        violations.append((path, node.lineno, 25))
    if (isinstance(node.func, ast.Attribute) and node.func.attr == "setDecimals"
            and path.name not in SPINBOX_EXEMPT_FILES and not suppressed(line, 34, suffix=".py")):
        if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, int):
            if node.args[0].value < SPINBOX_MAX_DECIMALS:
                violations.append((path, node.lineno, 34))
    is_test_file = "tests" in path.parts or path.name.startswith("test_")
    if not is_test_file:
        resolved_call = _resolve_call_name(node.func, aliases)
        if resolved_call in ("eval", "exec", "builtins.eval", "builtins.exec") and not suppressed(line, 92, suffix=".py"):
            violations.append((path, node.lineno, 92))
        elif resolved_call in ("os.system", "os.popen"):
            if not suppressed(line, 92, suffix=".py"):
                violations.append((path, node.lineno, 92))
        elif resolved_call.startswith("subprocess."):
            has_shell_true = any(
                kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                for kw in node.keywords
            )
            if has_shell_true:
                cmd_expr = node.args[0] if node.args else next((kw.value for kw in node.keywords if kw.arg == "args"), None)
                if cmd_expr is not None and not isinstance(cmd_expr, ast.Constant):
                    if not suppressed(line, 92, suffix=".py"):
                        violations.append((path, node.lineno, 92))
        if resolved_call in ("yaml.load", "yaml.unsafe_load"):
            has_safe = resolved_call != "yaml.unsafe_load" and any(
                kw.arg == "Loader" and (
                    (isinstance(kw.value, ast.Attribute) and kw.value.attr in ("SafeLoader", "CSafeLoader"))
                    or (isinstance(kw.value, ast.Name) and kw.value.id in ("SafeLoader", "CSafeLoader"))
                ) for kw in node.keywords
            )
            if not has_safe and not suppressed(line, 93, suffix=".py"):
                violations.append((path, node.lineno, 93))
        elif resolved_call in ("pickle.load", "pickle.loads", "_pickle.load", "_pickle.loads", "marshal.load", "marshal.loads"):
            if not suppressed(line, 93, suffix=".py"):
                violations.append((path, node.lineno, 93))
        if isinstance(node.func, ast.Attribute) and node.func.attr in ("execute", "executemany"):
            if node.args:
                first = node.args[0]
                if isinstance(first, ast.Call) and _base_name(first.func) == "text" and first.args:
                    first = first.args[0]
                receiver_name = _call_target_name(node.func)
                if receiver_name is None and isinstance(node.func.value, ast.Call):
                    receiver_name = _base_name(node.func.value.func)
                is_sql_target = (
                    "sql" in path.name.lower() or "db" in path.name.lower()
                    or (receiver_name in ("cursor", "cur", "db", "conn", "session"))
                )
                if is_sql_target and _is_dynamic_sql_expr(first, tainted_sql_vars):
                    if not suppressed(line, 94, suffix=".py"):
                        violations.append((path, node.lineno, 94))


def _check_ast_assert(node: ast.Assert, path: Path, line: str, violations: list[tuple[Path, int, int]]) -> None:
    if isinstance(node.test, ast.Constant) and node.test.value is True:
        if not suppressed(line, 96):
            violations.append((path, node.lineno, 96))
    elif isinstance(node.test, ast.Compare):
        if (isinstance(node.test.left, ast.Constant) and len(node.test.comparators) == 1
                and isinstance(node.test.comparators[0], ast.Constant)):
            if node.test.left.value == node.test.comparators[0].value and not suppressed(line, 96):
                violations.append((path, node.lineno, 96))


def _check_ast_constant(node: ast.Constant, path: Path, line: str, lines: list[str], violations: list[tuple[Path, int, int]]) -> None:
    if isinstance(node.value, str):
        is_test_file = "tests" in path.parts or path.name.startswith("test_")
        path_val = node.value
        if (
            not is_test_file
            and "://" not in path_val
            and HARDCODED_PATH_RE.search(path_val)
            and "example" not in path.name.lower()
            and not suppressed(line, 26)
        ):
            violations.append((path, node.lineno, 26))
        color_exempt = (
            is_test_file
            or any(tok in path.name.lower() for tok in ("theme", "palette", "color", "style", "diagram", "linter", "token"))
            or "ui_adapters" in path.parts
        )
        if not color_exempt and (HEX_COLOR_RE.match(path_val) or CSS_COLOR_VALUE_RE.search(path_val)) and not suppressed(line, 28):
            violations.append((path, node.lineno, 28))


def _check_ast_binop(node: ast.BinOp, path: Path, line: str, lines: list[str], violations: list[tuple[Path, int, int]]) -> None:
    if isinstance(node.op, ast.Mod) and isinstance(node.left, ast.Constant):
        if isinstance(node.left.value, str) and not suppressed(line, 16):
            violations.append((path, node.lineno, 16))


def _check_ast_try(node: ast.Try, path: Path, line: str, lines: list[str], violations: list[tuple[Path, int, int]]) -> None:
    branches = [node.body, node.orelse, node.finalbody] + [handler.body for handler in node.handlers]
    for branch in branches:
        for stmt in branch:
            for sub in [stmt, *_walk_without_nested_defs(stmt)]:
                if isinstance(sub, (ast.Import, ast.ImportFrom)):
                    subline = lines[sub.lineno - 1] if sub.lineno - 1 < len(lines) else ""
                    if not suppressed(subline, 22):
                        violations.append((path, sub.lineno, 22))


def _check_ast_dict(node: ast.Dict, path: Path, line: str, lines: list[str], violations: list[tuple[Path, int, int]]) -> None:
    seen_keys = set()
    for key in node.keys:
        if isinstance(key, ast.Constant) and isinstance(key.value, (str, int)):
            if key.value in seen_keys:
                key_line = lines[key.lineno - 1] if key.lineno - 1 < len(lines) else line
                if not suppressed(key_line, 43):
                    violations.append((path, key.lineno, 43))
            seen_keys.add(key.value)


def _is_import_preamble(node: ast.AST, source_segment_text: str) -> bool:
    if _is_docstring_or_dunder(node):
        return True
    if "sys.path" in source_segment_text or "_REPO_ROOT" in source_segment_text or "REPO_ROOT" in source_segment_text:
        return True
    return False


def scan_python_ast(
    path: Path,
    source: str,
    lines: list[str],
    violations: list[tuple[Path, int, int]],
    custom_cfg: CustomLinterConfig | None = None,
    tree: ast.AST | None = None,
) -> None:
    if tree is None:
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return

    seen_non_import_top_level = False

    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if seen_non_import_top_level:
                line = lines[node.lineno - 1] if node.lineno - 1 < len(lines) else ""
                if not suppressed(line, 12):
                    violations.append((path, node.lineno, 12))
        elif _is_import_preamble(node, ast.get_source_segment(source, node) or ""):
            continue
        else:
            seen_non_import_top_level = True

    protocol_method_ids: set[int] = set()
    sql_literal_vars: set[str] = set()
    tainted_sql_vars: set[str] = set()
    imported_aliases: dict[str, str] = {}
    sql_verb_re = re.compile(r"\b(?:SELECT|INSERT|UPDATE|DELETE)\b", re.IGNORECASE)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local_name = alias.asname or alias.name.split(".")[0]
                imported_aliases[local_name] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                local_name = alias.asname or alias.name
                imported_aliases[local_name] = f"{node.module}.{alias.name}"
        elif isinstance(node, ast.ClassDef) and any(_base_name(base) == "Protocol" for base in node.bases):
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    protocol_method_ids.add(id(sub))
        elif isinstance(node, ast.Assign):
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str) and sql_verb_re.search(node.value.value):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name):
                        sql_literal_vars.add(tgt.id)
            elif isinstance(node.value, (ast.JoinedStr, ast.BinOp, ast.Call)):
                expr_src = ast.get_source_segment(source, node.value) or ""
                references_sql = any(
                    isinstance(sub, ast.Name) and sub.id in (sql_literal_vars | tainted_sql_vars)
                    for sub in ast.walk(node.value)
                )
                if sql_verb_re.search(expr_src) or references_sql:
                    for tgt in node.targets:
                        if isinstance(tgt, ast.Name):
                            tainted_sql_vars.add(tgt.id)
        elif isinstance(node, ast.AnnAssign) and node.value is not None and isinstance(node.target, ast.Name):
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str) and sql_verb_re.search(node.value.value):
                sql_literal_vars.add(node.target.id)
            elif isinstance(node.value, (ast.JoinedStr, ast.BinOp, ast.Call)):
                expr_src = ast.get_source_segment(source, node.value) or ""
                references_sql = any(
                    isinstance(sub, ast.Name) and sub.id in (sql_literal_vars | tainted_sql_vars)
                    for sub in ast.walk(node.value)
                )
                if sql_verb_re.search(expr_src) or references_sql:
                    tainted_sql_vars.add(node.target.id)
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
            expr_src = ast.get_source_segment(source, node.value) or ""
            is_non_const_append = not (isinstance(node.value, ast.Constant) and isinstance(node.value.value, str))
            if (
                node.target.id in tainted_sql_vars
                or (node.target.id in sql_literal_vars and is_non_const_append)
                or sql_verb_re.search(expr_src)
            ):
                tainted_sql_vars.add(node.target.id)

    try_node_types: tuple[type, ...] = (ast.Try, ast.TryStar) if hasattr(ast, "TryStar") else (ast.Try,)
    for node in ast.walk(tree):
        line = lines[node.lineno - 1] if getattr(node, "lineno", 0) and node.lineno - 1 < len(lines) else ""

        if isinstance(node, ast.ImportFrom):
            _check_ast_import_from(node, path, line, lines, violations)
        elif isinstance(node, ast.ExceptHandler):
            _check_ast_except_handler(node, path, line, lines, violations)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _check_ast_function_def(
                node,
                path,
                line,
                lines,
                violations,
                is_protocol_method=id(node) in protocol_method_ids,
            )
        elif isinstance(node, ast.Return):
            _check_ast_return(node, path, line, lines, violations)
        elif isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            _check_ast_comprehension(node, path, line, lines, violations)
        elif isinstance(node, ast.Assign):
            _check_ast_assign(node, path, line, lines, violations)
        elif isinstance(node, ast.ClassDef):
            _check_ast_class_def(node, path, line, tree, lines, violations)
        elif isinstance(node, ast.Compare):
            _check_ast_compare(node, path, line, lines, violations)
        elif isinstance(node, ast.Name):
            _check_ast_name(node, path, line, lines, violations, custom_cfg=custom_cfg)
        elif isinstance(node, ast.arg):
            arg_name = node.arg
            allowed_extra = custom_cfg.allowed_vars if custom_cfg else set()
            banned_extra = custom_cfg.banned_vars if custom_cfg else set()
            if arg_name.lower() in banned_extra and not suppressed(line, 38):
                violations.append((path, node.lineno, 38))
            elif (
                arg_name not in ("self", "cls")
                and arg_name not in ALLOWED_SHORT_VARS
                and arg_name not in allowed_extra
                and (len(arg_name) == 1 or arg_name.lower() in VAGUE_VAR_NAMES)
                and not suppressed(line, 38)
            ):
                violations.append((path, node.lineno, 38))
        elif isinstance(node, ast.Call):
            _check_ast_call(
                node, path, line, lines, violations,
                tainted_sql_vars=tainted_sql_vars,
                imported_aliases=imported_aliases,
            )
        elif isinstance(node, ast.Constant):
            _check_ast_constant(node, path, line, lines, violations)
        elif isinstance(node, ast.BinOp):
            _check_ast_binop(node, path, line, lines, violations)
        elif isinstance(node, try_node_types):
            _check_ast_try(node, path, line, lines, violations)
        elif isinstance(node, ast.Dict):
            _check_ast_dict(node, path, line, lines, violations)
        elif isinstance(node, ast.Assert):
            _check_ast_assert(node, path, line, violations)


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
