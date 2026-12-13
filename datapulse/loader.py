"""Reading and validating dataset and code inputs."""
from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

MAX_CSV_COLUMNS = 500
MAX_CSV_ROWS = 100_000
MAX_CSV_CELLS = 500_000
MAX_FILE_SIZE_BYTES = 100 * 1024 * 1024  # 100 MB
SUPPORTED_CODE_EXTENSIONS = {".py", ".ipynb"}


class DataLoadError(ValueError):
    """User-facing validation error raised when an input file cannot be loaded."""


class DataLoadLimitError(DataLoadError):
    """Raised when a valid input exceeds configured analysis limits."""


@dataclass(frozen=True)
class CodeLocation:
    """Source location for a line in loaded Python or notebook code."""

    line: int
    cell_index: int | None = None
    cell_line: int | None = None


@dataclass(frozen=True)
class LoadedCode:
    """Normalized code text and line-mapping metadata without executing user code."""

    source: str
    file_type: str  # "py" | "ipynb"
    line_map: dict[int, CodeLocation] = field(default_factory=dict)
    filename: str | None = None


def _get_filename(file: Any) -> str | None:
    if isinstance(file, (str, Path)):
        return Path(file).name
    name = getattr(file, "name", None)
    return str(name) if name else None


def _read_text(file: Any, *, max_bytes: int = MAX_FILE_SIZE_BYTES, label: str = "file") -> str:
    """Read UTF-8 / UTF-8-SIG text from a path or file-like object."""
    if file is None:
        raise DataLoadError(f"No {label} provided.")

    if isinstance(file, (str, Path)):
        path = Path(file)
        if not path.exists():
            raise DataLoadError(f"{label.capitalize()} not found: {path}")
        if not path.is_file():
            raise DataLoadError(f"Expected a file path, got non-file: {path}")
        if path.stat().st_size > max_bytes:
            raise DataLoadError(
                f"The {label} exceeds the maximum supported size of {max_bytes // (1024 * 1024)} MB."
            )
        raw: bytes | str = path.read_bytes()
    elif hasattr(file, "read"):
        if hasattr(file, "seek"):
            try:
                file.seek(0)
            except (OSError, ValueError):
                pass
        raw = file.read()
    else:
        raise DataLoadError(f"Unsupported {label} input type: {type(file).__name__}.")

    if isinstance(raw, (bytes, bytearray)):
        if len(raw) > max_bytes:
            raise DataLoadError(
                f"The {label} exceeds the maximum supported size of {max_bytes // (1024 * 1024)} MB."
            )
        try:
            text = bytes(raw).decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise DataLoadError(
                f"Could not decode {label} as UTF-8. Please save it with UTF-8 encoding."
            ) from exc
    elif isinstance(raw, str):
        if len(raw.encode("utf-8")) > max_bytes:
            raise DataLoadError(
                f"The {label} exceeds the maximum supported size of {max_bytes // (1024 * 1024)} MB."
            )
        text = raw.lstrip("\ufeff")
    else:
        raise DataLoadError(f"Unexpected content type when reading {label}: {type(raw).__name__}.")

    if "\x00" in text:
        raise DataLoadError(f"Invalid {label} content: binary data is not supported.")

    return text


def _ensure_unique_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Guarantee column names are strings and unique even if upstream reader skipped deduplication."""
    if df.columns.is_unique and all(isinstance(col, str) for col in df.columns):
        return df

    seen: set[str] = set()
    unique_cols: list[str] = []
    for raw_col in df.columns:
        base = str(raw_col)
        candidate = base
        suffix = 1
        while candidate in seen:
            candidate = f"{base}.{suffix}"
            suffix += 1
        seen.add(candidate)
        unique_cols.append(candidate)

    result = df.copy()
    result.columns = unique_cols
    return result


def _validate_csv_column_count(text: str, max_columns: int) -> None:
    """Reject over-wide records before csv.reader allocates their field lists."""
    column_count = 1
    field_start = True
    in_quotes = False
    after_quote = False
    index = 0

    while index < len(text):
        char = text[index]

        if in_quotes:
            if char == '"':
                if index + 1 < len(text) and text[index + 1] == '"':
                    index += 2
                    continue
                in_quotes = False
                after_quote = True
            index += 1
            continue

        if after_quote:
            if char == ",":
                column_count += 1
                if column_count > max_columns:
                    raise DataLoadError(
                        f"CSV record exceeds the maximum supported {max_columns} columns."
                    )
                field_start = True
                after_quote = False
            elif char in "\r\n":
                column_count = 1
                field_start = True
                after_quote = False
            else:
                after_quote = False
                field_start = False
            index += 1
            continue

        if char == ",":
            column_count += 1
            if column_count > max_columns:
                raise DataLoadError(
                    f"CSV record exceeds the maximum supported {max_columns} columns."
                )
            field_start = True
        elif char in "\r\n":
            column_count = 1
            field_start = True
        elif char == '"' and field_start:
            in_quotes = True
            field_start = False
        else:
            field_start = False
        index += 1


def _validate_csv_structure(
    text: str,
    max_columns: int,
    max_rows: int,
    max_cells: int,
) -> None:
    """Validate header presence, column limit, and consistent row widths."""
    _validate_csv_column_count(text, max_columns)
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader, None)
    except csv.Error as exc:
        raise DataLoadError(f"Malformed CSV content: {exc}") from exc

    if header is None or len(header) == 0:
        raise DataLoadError("The CSV file contains no columns.")
    if len(header) > max_columns:
        raise DataLoadError(
            f"CSV has {len(header)} columns, which exceeds the maximum supported {max_columns}."
        )

    expected_cols = len(header)
    row_count = 0
    try:
        for row_num, row in enumerate(reader, start=2):
            if not row:
                continue
            row_count += 1
            if row_count > max_rows or row_count * expected_cols > max_cells:
                raise DataLoadLimitError("CSV exceeds the configured row or cell limit.")
            if len(row) != expected_cols:
                raise DataLoadError(
                    f"Malformed CSV content: row {row_num} has {len(row)} columns, "
                    f"expected {expected_cols}."
                )
    except csv.Error as exc:
        raise DataLoadError(f"Malformed CSV content: {exc}") from exc


def load_csv(
    file: Any,
    *,
    max_columns: int = MAX_CSV_COLUMNS,
    max_bytes: int = MAX_FILE_SIZE_BYTES,
    max_rows: int = MAX_CSV_ROWS,
    max_cells: int = MAX_CSV_CELLS,
) -> pd.DataFrame:
    """Read and validate a CSV from a path or file-like object (such as a Streamlit upload).

    Handles UTF-8 / UTF-8-SIG encoding, empty files, malformed CSVs, duplicate headers,
    and configured size/shape limits.
    """
    if max_rows < 1 or max_cells < 1:
        raise ValueError("CSV row and cell limits must be positive.")

    text = _read_text(file, max_bytes=max_bytes, label="CSV file")
    if not text.strip():
        raise DataLoadError("The CSV file is empty.")

    _validate_csv_structure(
        text,
        max_columns=max_columns,
        max_rows=max_rows,
        max_cells=max_cells,
    )

    try:
        df = pd.read_csv(io.StringIO(text), index_col=False)
    except pd.errors.EmptyDataError as exc:
        raise DataLoadError("The CSV file contains no data or column headers.") from exc
    except pd.errors.ParserError as exc:
        raise DataLoadError(f"Malformed CSV content: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise DataLoadError(
            "Could not decode CSV file as UTF-8. Please save it with UTF-8 encoding."
        ) from exc
    except ValueError as exc:
        raise DataLoadError(f"Invalid CSV content: {exc}") from exc

    if len(df.columns) == 0:
        raise DataLoadError("The CSV file contains no columns.")
    if len(df.columns) > max_columns:
        raise DataLoadError(
            f"CSV has {len(df.columns)} columns, which exceeds the maximum supported {max_columns}."
        )

    return _ensure_unique_columns(df)


def _extract_notebook_code(text: str, filename: str | None) -> LoadedCode:
    """Extract code cells and cell/line offsets from .ipynb JSON without executing anything."""
    try:
        notebook = json.loads(text)
    except json.JSONDecodeError as exc:
        raise DataLoadError(f"Invalid notebook file: malformed JSON ({exc.msg}).") from exc

    if not isinstance(notebook, dict) or not isinstance(notebook.get("cells"), list):
        raise DataLoadError("Invalid notebook file: expected a JSON object with a 'cells' list.")

    lines: list[str] = []
    line_map: dict[int, CodeLocation] = {}

    for cell_idx, cell in enumerate(notebook["cells"], start=1):
        if not isinstance(cell, dict):
            raise DataLoadError(f"Invalid notebook cell at index {cell_idx}: expected an object.")
        if cell.get("cell_type") != "code":
            continue

        raw_source = cell.get("source", "")
        if isinstance(raw_source, list):
            if not all(isinstance(part, str) for part in raw_source):
                raise DataLoadError(
                    f"Invalid notebook cell {cell_idx}: 'source' list entries must be strings."
                )
            cell_text = "".join(raw_source)
        elif isinstance(raw_source, str):
            cell_text = raw_source
        else:
            raise DataLoadError(
                f"Invalid notebook cell {cell_idx}: 'source' must be a string or list of strings."
            )

        if not cell_text.strip():
            continue

        cell_lines = cell_text.splitlines()
        for local_line, content in enumerate(cell_lines, start=1):
            lines.append(content)
            global_line = len(lines)
            line_map[global_line] = CodeLocation(
                line=global_line,
                cell_index=cell_idx,
                cell_line=local_line,
            )

    if not lines:
        raise DataLoadError("The notebook contains no non-empty code cells.")

    return LoadedCode(
        source="\n".join(lines),
        file_type="ipynb",
        line_map=line_map,
        filename=filename,
    )


def load_code_details(file: Any, *, max_bytes: int = MAX_FILE_SIZE_BYTES) -> LoadedCode:
    """Load Python (.py) or Jupyter Notebook (.ipynb) source with line-mapping metadata.

    Never executes uploaded code or notebooks.
    """
    filename = _get_filename(file)
    suffix = Path(filename).suffix.lower() if filename else ""
    if suffix and suffix not in SUPPORTED_CODE_EXTENSIONS:
        raise DataLoadError(
            f"Unsupported code file type '{suffix}'. Please upload a .py or .ipynb file."
        )

    text = _read_text(file, max_bytes=max_bytes, label="code file")
    if not text.strip():
        raise DataLoadError("The code file is empty.")

    is_notebook = suffix == ".ipynb"
    if not suffix and text.lstrip().startswith("{"):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict) and "cells" in parsed:
                is_notebook = True
        except json.JSONDecodeError:
            pass

    if is_notebook:
        return _extract_notebook_code(text, filename)

    py_lines = text.splitlines()
    line_map = {idx: CodeLocation(line=idx) for idx in range(1, len(py_lines) + 1)}
    return LoadedCode(
        source=text,
        file_type="py",
        line_map=line_map,
        filename=filename,
    )


def load_code(file: Any) -> str:
    """Return source text from a .py file, or concatenated code cells of a .ipynb."""
    return load_code_details(file).source
