"""Unit tests for datapulse.impact."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from datapulse.impact import find_column_usages, trace_impact, trace_impact_many
from datapulse.loader import load_code_details, load_csv
from datapulse.models import Finding, Severity
from datapulse.schema_diff import compare_schema

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def test_supported_ast_column_reference_patterns():
    code = """
import pandas as pd

customers = pd.read_csv("customers.csv")
a = customers["col_single"]
b = customers[["col_multi_a", "col_multi_b"]]
c = customers.col_attr
d = customers.loc[:, "col_loc"]
e = customers.loc[customers["col_filter"] > 0, ["col_loc_a", "col_loc_b"]]
f = customers.drop(columns=["col_drop"])
g = customers.dropna(subset=["col_dropna"])
h = customers.sort_values(by="col_sort")
i = customers.groupby(["col_group_a", "col_group_b"]).mean()
j = customers.loc["row_key_only"]
k = customers.shape
m = customers.count()
"""
    usages = find_column_usages(code)

    assert usages["col_single"] == [(5, 'a = customers["col_single"]')]
    assert usages["col_multi_a"] == [(6, 'b = customers[["col_multi_a", "col_multi_b"]]')]
    assert usages["col_multi_b"] == [(6, 'b = customers[["col_multi_a", "col_multi_b"]]')]
    assert usages["col_attr"] == [(7, "c = customers.col_attr")]
    assert usages["col_loc"] == [(8, 'd = customers.loc[:, "col_loc"]')]
    assert usages["col_filter"] == [
        (9, 'e = customers.loc[customers["col_filter"] > 0, ["col_loc_a", "col_loc_b"]]')
    ]
    assert usages["col_loc_a"] == [
        (9, 'e = customers.loc[customers["col_filter"] > 0, ["col_loc_a", "col_loc_b"]]')
    ]
    assert usages["col_loc_b"] == [
        (9, 'e = customers.loc[customers["col_filter"] > 0, ["col_loc_a", "col_loc_b"]]')
    ]
    assert usages["col_drop"] == [(10, 'f = customers.drop(columns=["col_drop"])')]
    assert usages["col_dropna"] == [(11, 'g = customers.dropna(subset=["col_dropna"])')]
    assert usages["col_sort"] == [(12, 'h = customers.sort_values(by="col_sort")')]
    assert usages["col_group_a"] == [
        (13, 'i = customers.groupby(["col_group_a", "col_group_b"]).mean()')
    ]
    assert usages["col_group_b"] == [
        (13, 'i = customers.groupby(["col_group_a", "col_group_b"]).mean()')
    ]

    # Row-key-only loc, known DataFrame attributes, and method calls are excluded.
    assert "row_key_only" not in usages
    assert "shape" not in usages
    assert "count" not in usages


def test_ignores_comments_unrelated_strings_and_non_df_variables():
    code = '''
"""Docstring mentioning df["age"] and monthly_income."""
# df["age"]
# customers.city
msg = "age"
print("monthly_income")
config = {"age": 30}
x = config["age"]
y = user.city
z = settings.get("churned")
'''
    assert find_column_usages(code) == {}


def test_syntax_errors_handled_gracefully():
    broken = 'df["age"]\ndef incomplete(:\n    pass\n'
    assert find_column_usages(broken) == {}

    finding = Finding("schema", Severity.WARNING, "Type changed", "detail", column="age")
    result = trace_impact(broken, [finding])
    assert len(result) == 1
    assert result[0].severity == Severity.WARNING
    assert result[0].code_refs == []


def test_trace_impact_on_sample_data_and_train_script():
    df_v1 = load_csv(SAMPLE_DIR / "customers_v1.csv")
    df_v2 = load_csv(SAMPLE_DIR / "customers_v2.csv")
    schema_findings = compare_schema(df_v1, df_v2)

    train_code = load_code_details(SAMPLE_DIR / "train.py")
    traced = trace_impact(train_code, schema_findings)
    by_col = {f.column: f for f in traced}

    # Renamed column monthly_income -> income_monthly is referenced on line 6 of train.py.
    assert by_col["monthly_income"].severity == Severity.CRITICAL
    assert len(by_col["monthly_income"].code_refs) == 1
    assert by_col["monthly_income"].code_refs[0].line == 6
    assert 'df[["age", "monthly_income"]]' in by_col["monthly_income"].code_refs[0].snippet

    # Type-changed age (WARNING from schema_diff) is referenced on lines 5 and 6 -> escalated to CRITICAL.
    assert by_col["age"].severity == Severity.CRITICAL
    assert [ref.line for ref in by_col["age"].code_refs] == [5, 6]

    # Type-changed churned (CRITICAL) is referenced on line 9.
    assert by_col["churned"].severity == Severity.CRITICAL
    assert [ref.line for ref in by_col["churned"].code_refs] == [9]

    # Added column referral_code is not referenced in train.py.
    assert by_col["referral_code"].severity == Severity.INFO
    assert by_col["referral_code"].code_refs == []


def test_removed_and_unaffected_columns_and_severity_escalation():
    code = """
df = pd.read_csv("data.csv")
vals = df["removed_col"]
ok = df["stable_col"]
warn_used = df["warn_col"]
"""
    findings = [
        Finding("schema", Severity.CRITICAL, "Column removed", "removed", column="removed_col"),
        Finding("quality", Severity.WARNING, "Missing up", "missing", column="warn_col"),
        Finding("quality", Severity.WARNING, "Unused warn", "unused", column="other_col"),
        Finding("quality", Severity.INFO, "Row count up", "rows", column=None),
    ]

    traced = trace_impact(code, findings)
    assert traced[0].severity == Severity.CRITICAL
    assert [r.line for r in traced[0].code_refs] == [3]

    # WARNING on warn_col is escalated to CRITICAL.
    assert traced[1].severity == Severity.CRITICAL
    assert [r.line for r in traced[1].code_refs] == [5]

    # Unused WARNING and dataset-level INFO remain unchanged.
    assert traced[2].severity == Severity.WARNING
    assert traced[2].code_refs == []
    assert traced[3].severity == Severity.INFO
    assert traced[3].code_refs == []


def test_jupyter_notebook_references_with_cell_offsets_and_magic_handling(tmp_path):
    marker = tmp_path / "executed.txt"
    nb_path = tmp_path / "pipeline.ipynb"
    nb = {
        "cells": [
            {"cell_type": "markdown", "source": ["# Exploratory Analysis"]},
            {
                "cell_type": "code",
                "source": [
                    "%matplotlib inline\n",
                    "import pandas as pd\n",
                    "df = pd.read_csv('customers.csv')\n",
                ],
            },
            {
                "cell_type": "code",
                "source": [
                    f'Path(r"{marker}").write_text("bad")\n',
                    'income = df["monthly_income"]\n',
                ],
            },
        ],
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    nb_path.write_text(json.dumps(nb), encoding="utf-8")

    findings = [
        Finding("schema", Severity.CRITICAL, "Possible rename", "rename", column="monthly_income")
    ]
    traced = trace_impact(nb_path, findings)

    assert not marker.exists()
    assert len(traced[0].code_refs) == 1
    ref = traced[0].code_refs[0]
    assert ref.line == 5
    assert "cell 3:line 2" in ref.snippet
    assert 'df["monthly_income"]' in ref.snippet


def test_multiple_files_and_line_references(tmp_path):
    script_a = tmp_path / "prep.py"
    script_a.write_text('df = load()\ndf = df.dropna(subset=["age"])\n', encoding="utf-8")

    nb_b = tmp_path / "train.ipynb"
    nb_b.write_text(
        json.dumps(
            {
                "cells": [
                    {"cell_type": "code", "source": ['x = df["age"]\n']},
                ]
            }
        ),
        encoding="utf-8",
    )

    findings = [Finding("quality", Severity.WARNING, "Missing up", "detail", column="age")]
    traced = trace_impact_many([script_a, nb_b], findings)

    assert traced[0].severity == Severity.CRITICAL
    assert len(traced[0].code_refs) == 2
    snippets = [ref.snippet for ref in traced[0].code_refs]
    assert any("prep.py" in s and 'subset=["age"]' in s for s in snippets)
    assert any("train.ipynb" in s and "cell 1:line 1" in s and 'df["age"]' in s for s in snippets)


def test_trace_impact_invalid_findings_type():
    with pytest.raises(TypeError):
        trace_impact("df['a']", "not-a-list")  # type: ignore[arg-type]
