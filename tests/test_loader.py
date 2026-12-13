"""Unit tests for datapulse.loader."""
from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

import datapulse.loader as loader_module
from datapulse.loader import (
    DataLoadError,
    DataLoadLimitError,
    load_code,
    load_code_details,
    load_csv,
)

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


class _NamedBytesIO(io.BytesIO):
    """Mimics Streamlit's UploadedFile (.name + .read/.seek)."""

    def __init__(self, initial_bytes: bytes, name: str) -> None:
        super().__init__(initial_bytes)
        self.name = name


def test_load_csv_from_sample_paths():
    df_v1 = load_csv(SAMPLE_DIR / "customers_v1.csv")
    df_v2 = load_csv(SAMPLE_DIR / "customers_v2.csv")

    assert df_v1.shape == (1000, 6)
    assert df_v2.shape == (1030, 7)
    assert "monthly_income" in df_v1.columns
    assert "income_monthly" in df_v2.columns


def test_load_csv_from_file_like_and_resets_cursor():
    stream = _NamedBytesIO(b"id,name\n1,Alice\n2,Bob\n", name="users.csv")
    stream.read()  # Move cursor to EOF to verify load_csv resets it.

    df = load_csv(stream)
    assert list(df.columns) == ["id", "name"]
    assert len(df) == 2


def test_load_csv_utf8_and_utf8_sig_bom():
    payload = "city,note\nIslamabad,caf\u00e9\nLahore,\u2713\n".encode("utf-8")
    bom_payload = b"\xef\xbb\xbf" + payload

    df_utf8 = load_csv(io.BytesIO(payload))
    df_bom = load_csv(io.BytesIO(bom_payload))

    assert list(df_utf8.columns) == ["city", "note"]
    assert list(df_bom.columns) == ["city", "note"]
    assert df_bom.loc[0, "note"] == "caf\u00e9"


def test_load_csv_duplicate_column_names():
    csv_bytes = b"a,a.1,a\n1,2,3\n4,5,6\n"
    df = load_csv(io.BytesIO(csv_bytes))

    assert df.columns.is_unique
    assert len(df.columns) == 3
    assert df.shape == (2, 3)


def test_load_csv_rejects_empty_and_whitespace_files(tmp_path):
    empty_file = tmp_path / "empty.csv"
    empty_file.write_bytes(b"")

    with pytest.raises(DataLoadError, match="empty"):
        load_csv(empty_file)

    with pytest.raises(DataLoadError, match="empty"):
        load_csv(io.StringIO("   \n\t  "))

    with pytest.raises(DataLoadError, match="No CSV file"):
        load_csv(None)


def test_load_csv_rejects_missing_and_non_utf8_and_binary(tmp_path):
    with pytest.raises(DataLoadError, match="not found"):
        load_csv(tmp_path / "does_not_exist.csv")

    with pytest.raises(DataLoadError, match="UTF-8"):
        load_csv(io.BytesIO(b"\xff\xfe\x00\x00invalid"))

    with pytest.raises(DataLoadError, match="binary"):
        load_csv(io.BytesIO(b"a,b\n1,\x002\n"))


def test_load_csv_rejects_malformed_and_too_wide_csv():
    malformed = io.BytesIO(b'a,b\n"unclosed quote,2\n')
    with pytest.raises(DataLoadError, match="Malformed CSV"):
        load_csv(malformed)

    extra_cols = io.BytesIO(b"a,b\n1,2,3\n")
    with pytest.raises(DataLoadError, match="Malformed CSV"):
        load_csv(extra_cols)

    wide = io.StringIO("c1,c2,c3,c4\n1,2,3,4\n")
    with pytest.raises(DataLoadError, match="exceeds"):
        load_csv(wide, max_columns=3)


@pytest.mark.parametrize(
    "content",
    [
        "a,b,c\n",
        "a,b\n1,2,3\n",
    ],
)
def test_load_csv_rejects_overwide_records_before_csv_reader(
    monkeypatch: pytest.MonkeyPatch,
    content: str,
):
    def unexpected_reader(*_args, **_kwargs):
        pytest.fail("csv.reader must not materialize an over-wide record")

    monkeypatch.setattr(loader_module.csv, "reader", unexpected_reader)

    with pytest.raises(DataLoadError, match="maximum supported 2 columns"):
        load_csv(io.StringIO(content), max_columns=2)


@pytest.mark.parametrize(
    "content",
    [
        "," * 1_100_000,
        "value\n" + "," * 1_100_000,
    ],
)
def test_load_csv_stops_delimiter_heavy_records_before_csv_reader(
    monkeypatch: pytest.MonkeyPatch,
    content: str,
):
    def unexpected_reader(*_args, **_kwargs):
        pytest.fail("csv.reader must not allocate millions of fields")

    monkeypatch.setattr(loader_module.csv, "reader", unexpected_reader)

    with pytest.raises(DataLoadError, match="maximum supported 500 columns"):
        load_csv(io.StringIO(content))


def test_load_csv_preserves_quoted_fields_at_column_limit():
    headers = [f"column_{index}" for index in range(500)]
    values = [str(index) for index in range(500)]
    values[0] = '"left, right"'
    values[-1] = '"say ""hello""\ncontinued"'
    csv_text = ",".join(headers) + "\n" + ",".join(values) + "\n"

    df = load_csv(io.StringIO(csv_text))

    assert df.shape == (1, 500)
    assert df.loc[0, "column_0"] == "left, right"
    assert df.loc[0, "column_499"] == 'say "hello"\ncontinued'


def test_load_csv_enforces_row_and_cell_limits_before_dataframe_creation():
    csv_text = "id,name\n1,Alice\n2,Bob\n"

    with pytest.raises(DataLoadLimitError, match="row or cell limit"):
        load_csv(io.StringIO(csv_text), max_rows=1)

    with pytest.raises(DataLoadLimitError, match="row or cell limit"):
        load_csv(io.StringIO(csv_text), max_cells=3)

    df = load_csv(io.StringIO(csv_text), max_rows=2, max_cells=4)
    assert df.shape == (2, 2)


def test_load_code_python_script_preserves_lines_and_does_not_execute(tmp_path):
    script_text = load_code(SAMPLE_DIR / "train.py")
    assert 'df[["age", "monthly_income"]]' in script_text

    marker = tmp_path / "should_not_exist.txt"
    dangerous_py = tmp_path / "danger.py"
    dangerous_py.write_text(
        f'from pathlib import Path\nPath(r"{marker}").write_text("executed")\nraise RuntimeError("boom")\n',
        encoding="utf-8",
    )

    loaded = load_code_details(dangerous_py)
    assert loaded.file_type == "py"
    assert loaded.line_map[1].line == 1
    assert loaded.line_map[3].line == 3
    assert not marker.exists()


def test_load_code_notebook_preserves_cell_offsets_and_does_not_execute(tmp_path):
    marker = tmp_path / "nb_executed.txt"
    nb = {
        "cells": [
            {"cell_type": "markdown", "source": ["# Heading\n", "Ignored markdown"]},
            {"cell_type": "code", "source": ["import pandas as pd\n", "df = pd.read_csv('x.csv')\n"]},
            {"cell_type": "code", "source": "   \n"},
            {
                "cell_type": "code",
                "source": [
                    f'open(r"{marker}", "w").write("ran")\n',
                    'ages = df["age"]\n',
                ],
            },
        ],
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    nb_stream = _NamedBytesIO(json.dumps(nb).encode("utf-8"), name="analysis.ipynb")

    details = load_code_details(nb_stream)
    assert details.file_type == "ipynb"
    assert not marker.exists()

    lines = details.source.splitlines()
    assert lines == [
        "import pandas as pd",
        "df = pd.read_csv('x.csv')",
        f'open(r"{marker}", "w").write("ran")',
        'ages = df["age"]',
    ]
    assert details.line_map[1].cell_index == 2
    assert details.line_map[1].cell_line == 1
    assert details.line_map[2].cell_index == 2
    assert details.line_map[2].cell_line == 2
    assert details.line_map[4].cell_index == 4
    assert details.line_map[4].cell_line == 2
    assert load_code(_NamedBytesIO(json.dumps(nb).encode("utf-8"), name="analysis.ipynb")) == details.source


@pytest.mark.parametrize(
    ("content", "filename", "match"),
    [
        (b"{not valid json", "bad.ipynb", "malformed JSON"),
        (json.dumps({"metadata": {}}).encode("utf-8"), "no_cells.ipynb", "cells"),
        (json.dumps({"cells": "not-a-list"}).encode("utf-8"), "bad_cells.ipynb", "cells"),
        (
            json.dumps({"cells": [{"cell_type": "markdown", "source": "# only md"}]}).encode("utf-8"),
            "no_code.ipynb",
            "no non-empty code cells",
        ),
        (
            json.dumps({"cells": [{"cell_type": "code", "source": 123}]}).encode("utf-8"),
            "bad_src.ipynb",
            "source",
        ),
        (b"hello", "notes.txt", "Unsupported code file type"),
        (b"   ", "empty.py", "empty"),
    ],
)
def test_load_code_rejects_invalid_inputs(content: bytes, filename: str, match: str):
    with pytest.raises(DataLoadError, match=match):
        load_code(_NamedBytesIO(content, name=filename))
