"""Token-efficient dictionary-interned formatters for linter and CLI tool outputs."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Mapping, Sequence


def compact_path(path: Path | str, root: Path | None = None) -> str:
    """Return a root-relative POSIX path when inside root, else normalized POSIX string."""
    raw = str(path).strip()
    if not raw:
        return ""
    if root is not None:
        try:
            root_resolved = root.resolve()
            cand = Path(raw)
            resolved = cand.resolve() if cand.is_absolute() else (root_resolved / cand).resolve()
            return resolved.relative_to(root_resolved).as_posix()
        except (OSError, ValueError):
            return raw.replace("\\", "/")
    return raw.replace("\\", "/")


def _normalize_root(root: Path | None) -> str:
    if root is None:
        return ""
    try:
        return root.resolve().as_posix()
    except OSError:
        return str(root).replace("\\", "/")


def build_file_table(
    paths: Sequence[Path | str],
    root: Path | None = None,
) -> tuple[dict[str, str], list[tuple[str, str]]]:
    """Map unique paths sorted deterministically to compact F1..FN identifiers."""
    unique_rel = sorted({compact_path(p, root) for p in paths})
    key_to_id: dict[str, str] = {}
    entries: list[tuple[str, str]] = []
    for idx, rel in enumerate(unique_rel, 1):
        fid = f"F{idx}"
        key_to_id[rel] = fid
        entries.append((fid, rel))
    return key_to_id, entries


def format_lint_report(
    violations: Sequence[tuple[Path | str, int, int]],
    *,
    root: Path | None,
    legend: Mapping[int, str],
    verbose: bool = False,
) -> str:
    """Render lint violations in compact dictionary form (or expanded when verbose)."""
    if not violations:
        return "None. Lint clean."

    codes_present = sorted({int(v[2]) for v in violations})
    if verbose:
        lines = ["LEGEND"]
        for code in codes_present:
            lines.append(f"{code} = {legend.get(code, f'Rule {code}')}")
        lines.append("")
        lines.append("VIOLATIONS")
        for path, lineno, code in sorted(violations, key=lambda v: (str(v[0]), int(v[1]), int(v[2]))):
            lines.append(f"{path}:{lineno} | code={code}")
        return "\n".join(lines)

    key_to_id, file_entries = build_file_table([v[0] for v in violations], root=root)
    grouped: dict[str, dict[int, list[int]]] = defaultdict(lambda: defaultdict(list))
    for path, lineno, code in violations:
        rel = compact_path(path, root)
        fid = key_to_id[rel]
        grouped[fid][int(code)].append(int(lineno))

    lines: list[str] = []
    root_str = _normalize_root(root)
    if root_str:
        lines.append(f"ROOT {root_str}")
    lines.append("FILES")
    for fid, rel in file_entries:
        lines.append(f"{fid} = {rel}")
    lines.append("")
    lines.append("RULES")
    for code in codes_present:
        lines.append(f"{code} = {legend.get(code, f'Rule {code}')}")
    lines.append("")
    lines.append("VIOLATIONS")
    for fid, _ in file_entries:
        rule_map = grouped[fid]
        parts: list[str] = []
        for code in sorted(rule_map):
            line_list = ",".join(str(ln) for ln in sorted(set(rule_map[code])))
            parts.append(f"{code}@{line_list}")
        lines.append(f"{fid}: {' '.join(parts)}")
    return "\n".join(lines)


def format_keyed_findings(
    findings: Sequence[tuple[Path | str, int, str, str]],
    *,
    root: Path | None,
    header: str = "",
    item_label: str = "FINDINGS",
    intern_min_count: int = 2,
    intern_min_len: int = 12,
) -> str:
    """Render (path, line, tag, detail) findings once per file and repeated phrase."""
    if not findings:
        return ""

    key_to_id, file_entries = build_file_table([f[0] for f in findings], root=root)

    detail_counts: dict[str, int] = defaultdict(int)
    for _, _, _, detail in findings:
        if len(detail) >= intern_min_len:
            detail_counts[detail] += 1

    dict_entries: list[tuple[str, str]] = []
    detail_to_id: dict[str, str] = {}
    for detail in sorted(d for d, cnt in detail_counts.items() if cnt >= intern_min_count):
        did = f"D{len(dict_entries) + 1}"
        detail_to_id[detail] = did
        dict_entries.append((did, detail))

    grouped_lines: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    for path, lineno, tag, detail in findings:
        rel = compact_path(path, root)
        fid = key_to_id[rel]
        val_ref = detail_to_id.get(detail, detail)
        grouped_lines[(fid, tag, val_ref)].append(int(lineno))

    lines: list[str] = []
    if header:
        lines.append(header)
    root_str = _normalize_root(root)
    if root_str:
        lines.append(f"ROOT {root_str}")
    lines.append("FILES")
    for fid, rel in file_entries:
        lines.append(f"{fid} = {rel}")
    if dict_entries:
        lines.append("DICT")
        for did, text in dict_entries:
            lines.append(f"{did} = {text}")
    lines.append(item_label)

    order_map = {fid: idx for idx, (fid, _) in enumerate(file_entries)}
    sorted_keys = sorted(grouped_lines, key=lambda k: (order_map.get(k[0], 0), min(grouped_lines[k]), k[1], k[2]))
    for fid, tag, val_ref in sorted_keys:
        line_nums = sorted(set(grouped_lines[(fid, tag, val_ref)]))
        loc = f"{fid}@{','.join(str(n) for n in line_nums)}" if any(n > 0 for n in line_nums) else fid
        tag_part = f" [{tag}]" if tag else ""
        val_part = f" {val_ref}" if val_ref else ""
        lines.append(f"{loc}{tag_part}{val_part}")
    return "\n".join(lines)
