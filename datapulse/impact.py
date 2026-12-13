"""Static AST change-impact tracing for Python scripts and Jupyter notebooks."""
from __future__ import annotations

import ast
from collections.abc import Iterable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from .loader import LoadedCode, load_code_details
from .models import CodeReference, Finding, Severity

_COMMON_DF_NAMES = {
    "df",
    "data",
    "dataset",
    "frame",
    "table",
    "train",
    "test",
    "val",
    "valid",
    "raw",
    "clean",
    "merged",
    "grouped",
    "subset",
    "x",
    "x_train",
    "x_test",
    "x_val",
    "df_old",
    "df_new",
    "old_df",
    "new_df",
}

_NON_DF_NAMES = {
    "config",
    "cfg",
    "settings",
    "params",
    "kwargs",
    "args",
    "options",
    "opts",
    "env",
    "environ",
    "os",
    "sys",
    "json",
    "pd",
    "np",
    "st",
    "plt",
    "headers",
    "response",
    "resp",
    "request",
    "req",
    "session",
    "cache",
    "meta",
    "metadata",
    "payload",
    "user",
    "self",
    "cls",
    "metrics",
    "scores",
    "counts",
    "mapping",
    "lookup",
    "dict",
}

_COLUMN_KEYWORD_ARGS = {
    "columns",
    "subset",
    "by",
    "on",
    "left_on",
    "right_on",
    "index",
    "values",
    "usecols",
    "parse_dates",
    "keys",
}

_POSITIONAL_COLUMN_METHODS = {
    "groupby",
    "sort_values",
    "drop_duplicates",
    "set_index",
}

_DATAFRAME_PRODUCER_METHODS = {
    "read_csv",
    "read_parquet",
    "read_excel",
    "read_json",
    "read_sql",
    "read_table",
    "DataFrame",
    "load_csv",
    "dropna",
    "drop",
    "fillna",
    "assign",
    "rename",
    "replace",
    "copy",
    "merge",
    "join",
    "sort_values",
    "reset_index",
    "set_index",
    "drop_duplicates",
    "query",
    "loc",
    "iloc",
    "head",
    "tail",
    "sample",
}

_KNOWN_PANDAS_ATTRS = {
    "loc",
    "iloc",
    "at",
    "iat",
    "columns",
    "index",
    "dtypes",
    "dtype",
    "shape",
    "values",
    "size",
    "empty",
    "t",
    "ndim",
    "head",
    "tail",
    "info",
    "describe",
    "dropna",
    "drop",
    "fillna",
    "isna",
    "isnull",
    "notna",
    "notnull",
    "astype",
    "assign",
    "copy",
    "merge",
    "join",
    "groupby",
    "sort_values",
    "reset_index",
    "set_index",
    "rename",
    "replace",
    "apply",
    "map",
    "mean",
    "median",
    "std",
    "var",
    "min",
    "max",
    "sum",
    "count",
    "nunique",
    "unique",
    "value_counts",
    "to_csv",
    "to_dict",
    "to_numpy",
    "to_list",
    "tolist",
    "plot",
    "cat",
    "str",
    "dt",
    "iloc",
    "loc",
    "drop_duplicates",
}


def _is_df_like_name(name: str) -> bool:
    """Return True if a variable name is plausibly a DataFrame reference."""
    lower = name.lower()
    if lower in _NON_DF_NAMES:
        return False
    if lower in _COMMON_DF_NAMES:
        return True
    return lower.startswith(("df_", "data_", "train_", "test_")) or lower.endswith(
        ("_df", "_data", "_frame", "_table", "_dataset")
    )


def _extract_string_literals(node: ast.AST) -> list[str]:
    """Extract literal column names from a string or list/tuple/set of strings."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value] if node.value else []
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        cols: list[str] = []
        for elt in node.elts:
            if isinstance(elt, ast.Constant) and isinstance(elt.value, str) and elt.value:
                cols.append(elt.value)
        return cols
    return []


def _root_name(node: ast.AST) -> str | None:
    """Resolve root variable name of an expression like df.loc or df.copy()."""
    cur = node
    while True:
        if isinstance(cur, ast.Name):
            return cur.id
        if isinstance(cur, ast.Attribute):
            cur = cur.value
            continue
        if isinstance(cur, ast.Subscript):
            cur = cur.value
            continue
        if isinstance(cur, ast.Call):
            cur = cur.func
            continue
        return None


def _looks_like_df_expr(node: ast.AST, tracked_dfs: set[str]) -> bool:
    """Determine whether an AST expression plausibly evaluates to a DataFrame/Series."""
    root = _root_name(node)
    if root is None:
        return isinstance(node, ast.Call)
    if root in tracked_dfs:
        return True
    if root.lower() in _NON_DF_NAMES:
        return False
    return _is_df_like_name(root)


def _collect_tracked_dataframes(tree: ast.AST) -> set[str]:
    """Identify variable names assigned from DataFrame-producing calls or subscripts."""
    tracked: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = node.targets
            value = node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets = [node.target]
            value = node.value
        else:
            continue

        is_df_rhs = False
        if isinstance(value, ast.Call):
            func_name = (
                value.func.attr
                if isinstance(value.func, ast.Attribute)
                else value.func.id
                if isinstance(value.func, ast.Name)
                else None
            )
            if func_name in _DATAFRAME_PRODUCER_METHODS:
                is_df_rhs = True
            elif isinstance(value.func, ast.Attribute) and _looks_like_df_expr(
                value.func.value, tracked
            ):
                is_df_rhs = True
        elif isinstance(value, ast.Subscript) and _looks_like_df_expr(value.value, tracked):
            is_df_rhs = True

        if is_df_rhs:
            for target in targets:
                if isinstance(target, ast.Name) and target.id.lower() not in _NON_DF_NAMES:
                    tracked.add(target.id)
    return tracked


def _parse_ast_safely(source: str) -> ast.AST | None:
    """Parse Python source into an AST, handling syntax errors and notebook magics safely."""
    try:
        return ast.parse(source)
    except SyntaxError:
        # Retry after blanking IPython magic/shell lines while preserving line numbers.
        cleaned_lines = [
            "" if line.lstrip().startswith(("%", "!")) else line
            for line in source.splitlines()
        ]
        try:
            return ast.parse("\n".join(cleaned_lines))
        except SyntaxError:
            return None


class _ColumnUsageVisitor(ast.NodeVisitor):
    """AST visitor collecting referenced column names and 1-based line numbers."""

    def __init__(self, tracked_dfs: set[str]) -> None:
        self.tracked_dfs = tracked_dfs
        self.occurrences: dict[str, list[int]] = {}
        self._call_func_nodes: set[int] = set()

    def _record(self, col: str, lineno: int) -> None:
        self.occurrences.setdefault(col, []).append(lineno)

    def visit_Call(self, node: ast.Call) -> None:
        if isinstance(node.func, ast.Attribute):
            self._call_func_nodes.add(id(node.func))

        is_df_call = False
        method_name: str | None = None
        if isinstance(node.func, ast.Attribute):
            method_name = node.func.attr
            is_df_call = _looks_like_df_expr(node.func.value, self.tracked_dfs)
        elif isinstance(node.func, ast.Name):
            method_name = node.func.id
            is_df_call = method_name in {"read_csv", "merge", "concat"}

        if is_df_call:
            for kw in node.keywords:
                if kw.arg in _COLUMN_KEYWORD_ARGS:
                    for col in _extract_string_literals(kw.value):
                        self._record(col, getattr(kw.value, "lineno", node.lineno))

            if method_name in _POSITIONAL_COLUMN_METHODS and node.args:
                first_arg = node.args[0]
                for col in _extract_string_literals(first_arg):
                    self._record(col, getattr(first_arg, "lineno", node.lineno))

        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        # Pattern 1: df.loc[rows, "col"] / df.loc[:, ["a", "b"]] / df.at[row, "col"]
        if isinstance(node.value, ast.Attribute) and node.value.attr in {"loc", "at"}:
            if _looks_like_df_expr(node.value.value, self.tracked_dfs):
                if isinstance(node.slice, ast.Tuple) and len(node.slice.elts) >= 2:
                    col_slice = node.slice.elts[1]
                    for col in _extract_string_literals(col_slice):
                        self._record(col, getattr(col_slice, "lineno", node.lineno))
            self.generic_visit(node)
            return

        # Pattern 2: df["col"] or df[["col_a", "col_b"]]
        if _looks_like_df_expr(node.value, self.tracked_dfs):
            for col in _extract_string_literals(node.slice):
                self._record(col, getattr(node.slice, "lineno", node.lineno))

        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        # Ignore method calls (df.dropna()) and known pandas/DataFrame attributes.
        if id(node) not in self._call_func_nodes:
            attr = node.attr
            if (
                not attr.startswith("_")
                and attr.lower() not in _KNOWN_PANDAS_ATTRS
                and _looks_like_df_expr(node.value, self.tracked_dfs)
            ):
                # Only treat as column access when directly on a Name/Subscript (e.g., df.age),
                # avoiding chained attributes like df.city.cat.codes.
                if isinstance(node.value, ast.Name):
                    self._record(attr, node.lineno)

        self.generic_visit(node)


def _coerce_loaded_code(code: str | Path | LoadedCode | Any) -> LoadedCode:
    """Normalize supported code inputs into a LoadedCode without executing anything."""
    if isinstance(code, LoadedCode):
        return code
    if isinstance(code, str):
        return LoadedCode(source=code, file_type="py")
    return load_code_details(code)


def _format_snippet(
    line_num: int,
    raw_line: str,
    loaded: LoadedCode,
    source_name: str | None = None,
) -> tuple[int, str]:
    """Resolve display line number and contextual snippet (including notebook cell offsets)."""
    loc = loaded.line_map.get(line_num)
    prefix_parts: list[str] = []
    if source_name:
        prefix_parts.append(source_name)
    elif loaded.filename:
        prefix_parts.append(loaded.filename)

    if loc is not None and loc.cell_index is not None and loc.cell_line is not None:
        prefix_parts.append(f"cell {loc.cell_index}:line {loc.cell_line}")

    snippet = raw_line.strip()
    if prefix_parts:
        snippet = f"[{' | '.join(prefix_parts)}] {snippet}"
    return line_num, snippet


def find_column_usages(
    code: str | Path | LoadedCode | Any,
    *,
    source_name: str | None = None,
) -> dict[str, list[tuple[int, str]]]:
    """Map column name -> [(line number, source snippet)] via static AST analysis.

    Supports Python strings, Path objects, file-like uploads (.py / .ipynb), and LoadedCode.
    Returns an empty dict gracefully if the code cannot be parsed cleanly.
    """
    loaded = _coerce_loaded_code(code)
    if not loaded.source.strip():
        return {}

    tree = _parse_ast_safely(loaded.source)
    if tree is None:
        return {}

    tracked_dfs = _collect_tracked_dataframes(tree)
    visitor = _ColumnUsageVisitor(tracked_dfs)
    visitor.visit(tree)

    source_lines = loaded.source.splitlines()
    usages: dict[str, list[tuple[int, str]]] = {}

    for col, line_nums in visitor.occurrences.items():
        seen: set[tuple[int, str]] = set()
        entries: list[tuple[int, str]] = []
        for line_num in sorted(line_nums):
            raw_line = source_lines[line_num - 1] if 1 <= line_num <= len(source_lines) else ""
            resolved_line, snippet = _format_snippet(
                line_num, raw_line, loaded, source_name=source_name
            )
            item = (resolved_line, snippet)
            if item not in seen:
                seen.add(item)
                entries.append(item)
        if entries:
            usages[col] = entries

    return usages


def _matching_usage_refs(
    finding: Finding,
    usages: dict[str, list[tuple[int, str]]],
) -> list[CodeReference]:
    """Find CodeReference matches for a finding's target column."""
    if not finding.column:
        return []
    hits = usages.get(finding.column, [])
    return [CodeReference(line=line, snippet=snippet) for line, snippet in hits]


def trace_impact(
    code: str | Path | LoadedCode | Any,
    findings: list[Finding],
    *,
    source_name: str | None = None,
) -> list[Finding]:
    """Attach CodeReference objects to findings referenced in code and escalate severity.

    Findings whose column appears in the analyzed code receive CodeReference entries,
    and WARNING findings referenced by code are escalated to CRITICAL.
    """
    if not isinstance(findings, list):
        raise TypeError("findings must be a list of Finding objects.")

    usages = find_column_usages(code, source_name=source_name)
    if not usages:
        return [replace(f, code_refs=list(f.code_refs)) for f in findings]

    updated: list[Finding] = []
    for finding in findings:
        new_refs = _matching_usage_refs(finding, usages)
        if not new_refs:
            updated.append(replace(finding, code_refs=list(finding.code_refs)))
            continue

        merged_refs = list(finding.code_refs)
        existing_pairs = {(ref.line, ref.snippet) for ref in merged_refs}
        for ref in new_refs:
            if (ref.line, ref.snippet) not in existing_pairs:
                merged_refs.append(ref)
                existing_pairs.add((ref.line, ref.snippet))
        merged_refs.sort(key=lambda ref: (ref.line, ref.snippet))

        severity = Severity.CRITICAL if finding.severity == Severity.WARNING else finding.severity
        updated.append(replace(finding, severity=severity, code_refs=merged_refs))

    return updated


def trace_impact_many(
    sources: Mapping[str, Any] | Iterable[Any],
    findings: list[Finding],
) -> list[Finding]:
    """Trace code impact across multiple Python files or notebooks sequentially."""
    current = [replace(f, code_refs=list(f.code_refs)) for f in findings]
    if isinstance(sources, Mapping):
        for name, src in sources.items():
            current = trace_impact(src, current, source_name=str(name))
        return current

    for idx, src in enumerate(sources, start=1):
        fallback_name = src.name if isinstance(src, Path) else getattr(src, "name", f"file_{idx}")
        current = trace_impact(src, current, source_name=str(fallback_name))
    return current
