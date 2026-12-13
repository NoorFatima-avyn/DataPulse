"""HTTP tests for the FastAPI backend."""
from __future__ import annotations

import asyncio
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from api import main as api_main
from api.analysis import AnalysisResult
from api.analysis import analyze_datasets as real_analyze_datasets
from api.main import create_app


def _files(
    *,
    old_name: str = "old.csv",
    new_name: str = "new.csv",
    old_content: bytes = b"id,value\n1,10\n",
    new_content: bytes = b"id,value\n1,11\n",
) -> dict[str, tuple[str, bytes, str]]:
    return {
        "old_csv": (old_name, old_content, "text/csv"),
        "new_csv": (new_name, new_content, "text/csv"),
    }


def _result() -> AnalysisResult:
    return AnalysisResult(
        report={"summary": {"health_score": 95}},
        markdown_report="# DataPulse Report",
    )


def _large_csv(row_count: int = 12_000) -> bytes:
    rows = (f"{row},{row % 10}\n".encode() for row in range(row_count))
    return b"id,value\n" + b"".join(rows)


def _multipart_body(old_content: bytes, new_content: bytes) -> bytes:
    return b"".join(
        [
            b'--test\r\nContent-Disposition: form-data; name="old_csv"; filename="old.csv"\r\n'
            b"Content-Type: text/csv\r\n\r\n",
            old_content,
            b'\r\n--test\r\nContent-Disposition: form-data; name="new_csv"; filename="new.csv"\r\n'
            b"Content-Type: text/csv\r\n\r\n",
            new_content,
            b"\r\n--test--\r\n",
        ]
    )


def _assert_real_analysis_receives(
    monkeypatch: pytest.MonkeyPatch,
    old_content: bytes,
    new_content: bytes,
) -> list[bool]:
    received: list[bool] = []

    def inspect_inputs(
        old_csv: Any,
        new_csv: Any,
        code_file: Any = None,
        **limits: Any,
    ) -> AnalysisResult:
        assert old_csv.read() == old_content
        assert new_csv.read() == new_content
        old_csv.seek(0)
        new_csv.seek(0)
        received.append(True)
        return real_analyze_datasets(old_csv, new_csv, code_file, **limits)

    monkeypatch.setattr("api.main.analyze_datasets", inspect_inputs)
    return received


def _post_without_content_length(
    app: Any,
    chunks: list[bytes],
    *,
    receive_delay: float = 0,
) -> tuple[int, bytes]:
    async def invoke() -> tuple[int, bytes]:
        incoming = [
            {
                "type": "http.request",
                "body": chunk,
                "more_body": index < len(chunks) - 1,
            }
            for index, chunk in enumerate(chunks)
        ]
        if not incoming:
            incoming.append({"type": "http.request", "body": b"", "more_body": False})
        sent: list[dict[str, Any]] = []

        async def receive() -> dict[str, Any]:
            if receive_delay:
                await asyncio.sleep(receive_delay)
            if incoming:
                return incoming.pop(0)
            return {"type": "http.disconnect"}

        async def send(message: dict[str, Any]) -> None:
            sent.append(message)

        scope: dict[str, Any] = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": ANALYZE_PATH,
            "raw_path": ANALYZE_PATH.encode(),
            "query_string": b"",
            "root_path": "",
            "headers": [(b"content-type", b"multipart/form-data; boundary=test")],
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
            "extensions": {},
        }
        await app(scope, receive, send)
        response_start = next(message for message in sent if message["type"] == "http.response.start")
        response_body = b"".join(
            message.get("body", b"")
            for message in sent
            if message["type"] == "http.response.body"
        )
        return response_start["status"], response_body

    return asyncio.run(invoke())


def test_health_endpoint_returns_running_status():
    response = TestClient(create_app()).get("/api/v1/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_upload_limit_defaults_below_vercel_limit_and_allows_beta_override(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("DATAPULSE_MAX_UPLOAD_BYTES", raising=False)
    assert api_main._settings_from_env().max_upload_bytes == 4 * 1024 * 1024

    monkeypatch.setenv("DATAPULSE_MAX_UPLOAD_BYTES", str(20 * 1024 * 1024))
    assert api_main._settings_from_env().max_upload_bytes == 20 * 1024 * 1024


def test_vercel_does_not_require_cors_origins(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("DATAPULSE_CORS_ORIGINS", raising=False)

    app = api_main.create_app()

    assert api_main._settings_from_env().cors_origins == ()
    assert all(middleware.cls is not api_main.CORSMiddleware for middleware in app.user_middleware)


def test_analyze_returns_structured_report_and_markdown(monkeypatch: pytest.MonkeyPatch):
    seen: list[tuple[str, str, Any]] = []

    def fake_analyze(
        old_csv: Any,
        new_csv: Any,
        code_file: Any = None,
        **_limits: Any,
    ) -> AnalysisResult:
        seen.append((old_csv.name, new_csv.name, code_file))
        assert old_csv.read() == b"id,value\n1,10\n"
        assert new_csv.read() == b"id,value\n1,11\n"
        return _result()

    monkeypatch.setattr("api.main.analyze_datasets", fake_analyze)
    response = TestClient(create_app()).post(ANALYZE_PATH, files=_files())

    assert response.status_code == 200
    assert response.json() == {
        "report": {"summary": {"health_score": 95}},
        "markdown_report": "# DataPulse Report",
    }
    assert seen == [("old.csv", "new.csv", None)]


def test_upload_spool_is_closed_after_analysis(
    monkeypatch: pytest.MonkeyPatch,
):
    created: list[Any] = []
    original = api_main.tempfile.SpooledTemporaryFile

    def tracked_spool(*args: Any, **kwargs: Any) -> Any:
        spool = original(*args, **kwargs)
        created.append(spool)
        return spool

    monkeypatch.setattr(api_main.tempfile, "SpooledTemporaryFile", tracked_spool)
    monkeypatch.setattr("api.main.analyze_datasets", lambda *_args, **_kwargs: _result())

    response = TestClient(create_app()).post(ANALYZE_PATH, files=_files())

    assert response.status_code == 200
    assert created and all(spool.closed for spool in created)


def test_large_multipart_upload_reaches_analysis_with_complete_files(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("DATAPULSE_MAX_UPLOAD_BYTES", str(1024 * 1024))
    old_content = _large_csv()
    new_content = b"id,value\n1,11\n"
    assert len(old_content) > 64 * 1024
    received = _assert_real_analysis_receives(monkeypatch, old_content, new_content)

    response = TestClient(create_app()).post(
        ANALYZE_PATH,
        files={
            "old_csv": ("old.csv", old_content, "text/csv"),
            "new_csv": ("new.csv", new_content, "text/csv"),
        },
    )

    assert response.status_code == 200
    assert received == [True]
    assert response.json()["report"]["datasets"]["old"]["row_count"] == 12_000


def test_missing_required_csv_returns_422():
    response = TestClient(create_app()).post(
        ANALYZE_PATH,
        files={"old_csv": ("old.csv", b"id\n1\n", "text/csv")},
    )

    assert response.status_code == 422


@pytest.mark.parametrize("field", ["old_csv", "new_csv"])
def test_invalid_csv_extension_returns_415(
    monkeypatch: pytest.MonkeyPatch,
    field: str,
):
    files = _files()
    files[field] = ("dataset.txt", b"id\n1\n", "text/plain")
    monkeypatch.setattr(
        "api.main.analyze_datasets",
        lambda *_args, **_kwargs: pytest.fail("analysis must not run for an invalid extension"),
    )

    response = TestClient(create_app()).post(ANALYZE_PATH, files=files)

    assert response.status_code == 415
    assert field in response.json()["detail"]


def test_invalid_csv_contents_return_422(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("api.main.analyze_datasets", real_analyze_datasets)
    files = _files(old_content=b"id,value\n1,10,extra\n")

    response = TestClient(create_app()).post(ANALYZE_PATH, files=files)

    assert response.status_code == 422
    assert "invalid" in response.json()["detail"].lower()
    assert "extra" not in response.json()["detail"]


def test_unsupported_code_extension_returns_415(
    monkeypatch: pytest.MonkeyPatch,
):
    files = _files()
    files["code_file"] = ("consumer.txt", b"not executed", "text/plain")
    monkeypatch.setattr(
        "api.main.analyze_datasets",
        lambda *_args, **_kwargs: pytest.fail("analysis must not run for an invalid extension"),
    )

    response = TestClient(create_app()).post(ANALYZE_PATH, files=files)

    assert response.status_code == 415
    assert ".py or .ipynb" in response.json()["detail"]


def test_optional_code_file_is_passed_with_sanitized_filename(
    monkeypatch: pytest.MonkeyPatch,
):
    code_names: list[str] = []

    def fake_analyze(
        _old_csv: Any,
        _new_csv: Any,
        code_file: Any = None,
        **_limits: Any,
    ) -> AnalysisResult:
        assert code_file is not None
        code_names.append(code_file.name)
        assert code_file.read() == b"df = load_csv('new.csv')\nselected = df['value']\n"
        return _result()

    monkeypatch.setattr("api.main.analyze_datasets", fake_analyze)
    files = _files()
    files["code_file"] = (
        "../../consumer.py",
        b"df = load_csv('new.csv')\nselected = df['value']\n",
        "text/x-python",
    )

    response = TestClient(create_app()).post(ANALYZE_PATH, files=files)

    assert response.status_code == 200
    assert code_names == ["consumer.py"]


def test_oversized_upload_is_rejected_before_analysis(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATAPULSE_MAX_UPLOAD_BYTES", "4")
    monkeypatch.setattr(
        "api.main.analyze_datasets",
        lambda *_args, **_kwargs: pytest.fail("analysis must not run for oversized uploads"),
    )

    response = TestClient(create_app()).post(
        ANALYZE_PATH,
        files=_files(old_content=b"id\n123\n"),
    )

    assert response.status_code == 413


def test_chunked_upload_without_content_length_is_limited_and_cleaned_up(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("DATAPULSE_MAX_UPLOAD_BYTES", str(64 * 1024))
    monkeypatch.setattr(
        "api.main.analyze_datasets",
        lambda *_args, **_kwargs: pytest.fail("analysis must not run for oversized uploads"),
    )
    created: list[Any] = []
    original = api_main.tempfile.SpooledTemporaryFile

    def tracked_spool(*args: Any, **kwargs: Any) -> Any:
        spool = original(*args, **kwargs)
        created.append(spool)
        return spool

    monkeypatch.setattr(api_main.tempfile, "SpooledTemporaryFile", tracked_spool)
    status_code, response_body = _post_without_content_length(
        create_app(),
        [b"x" * (64 * 1024), b"y"],
    )

    assert status_code == 413
    assert json.loads(response_body)["detail"].startswith("Request body exceeds")
    assert created and all(spool.closed for spool in created)


def test_request_body_is_replayed_across_multiple_chunks(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATAPULSE_MAX_UPLOAD_BYTES", str(1024 * 1024))
    request_body = b"x" * (2 * 64 * 1024 + 17)
    replayed_chunks: list[bytes] = []

    async def capture_body(scope: Any, receive: Any, send: Any) -> None:
        while True:
            message = await receive()
            replayed_chunks.append(message.get("body", b""))
            if not message.get("more_body", False):
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    middleware = api_main._RequestBodyLimitMiddleware(capture_body)
    status_code, response_body = _post_without_content_length(
        middleware,
        [request_body[:50_000], request_body[50_000:]],
    )

    assert status_code == 200
    assert response_body == b"ok"
    assert [len(chunk) for chunk in replayed_chunks] == [64 * 1024, 64 * 1024, 17]
    assert b"".join(replayed_chunks) == request_body


def test_valid_chunked_multipart_upload_over_64_kib_reaches_analysis(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("DATAPULSE_MAX_UPLOAD_BYTES", str(1024 * 1024))
    old_content = _large_csv()
    new_content = b"id,value\n1,11\n"
    body = _multipart_body(old_content, new_content)
    assert len(body) > 64 * 1024
    received = _assert_real_analysis_receives(monkeypatch, old_content, new_content)
    created: list[Any] = []
    original = api_main.tempfile.SpooledTemporaryFile

    def tracked_spool(*args: Any, **kwargs: Any) -> Any:
        spool = original(*args, **kwargs)
        created.append(spool)
        return spool

    monkeypatch.setattr(api_main.tempfile, "SpooledTemporaryFile", tracked_spool)
    chunks = [body[index : index + 32 * 1024] for index in range(0, len(body), 32 * 1024)]
    status_code, response_body = _post_without_content_length(create_app(), chunks)

    assert status_code == 200
    assert json.loads(response_body)["report"]["datasets"]["old"]["row_count"] == 12_000
    assert received == [True]
    assert created and all(spool.closed for spool in created)


def test_upload_spool_is_closed_after_analysis_failure(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("DATAPULSE_MAX_UPLOAD_BYTES", str(1024 * 1024))
    old_content = _large_csv()
    created: list[Any] = []
    original = api_main.tempfile.SpooledTemporaryFile

    def tracked_spool(*args: Any, **kwargs: Any) -> Any:
        spool = original(*args, **kwargs)
        created.append(spool)
        return spool

    def fail_analysis(*_args: Any, **_kwargs: Any) -> AnalysisResult:
        raise RuntimeError("analysis failed")

    monkeypatch.setattr(api_main.tempfile, "SpooledTemporaryFile", tracked_spool)
    monkeypatch.setattr("api.main.analyze_datasets", fail_analysis)
    response = TestClient(create_app()).post(
        ANALYZE_PATH,
        files={
            "old_csv": ("old.csv", old_content, "text/csv"),
            "new_csv": ("new.csv", b"id,value\n1,11\n", "text/csv"),
        },
    )

    assert response.status_code == 500
    assert created and all(spool.closed for spool in created)


def test_chunked_upload_within_limit_is_processed(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATAPULSE_MAX_UPLOAD_BYTES", "4096")
    analyzed: list[bool] = []
    monkeypatch.setattr(
        "api.main.analyze_datasets",
        lambda *_args, **_kwargs: (analyzed.append(True) or _result()),
    )
    body = (
        b'--test\r\nContent-Disposition: form-data; name="old_csv"; filename="old.csv"\r\n'
        b"Content-Type: text/csv\r\n\r\nid,value\n1,10\n\r\n"
        b'--test\r\nContent-Disposition: form-data; name="new_csv"; filename="new.csv"\r\n'
        b"Content-Type: text/csv\r\n\r\nid,value\n1,11\n\r\n"
        b"--test--\r\n"
    )
    chunks = [body[:45], body[45:110], body[110:]]

    status_code, response_body = _post_without_content_length(create_app(), chunks)

    assert status_code == 200
    assert json.loads(response_body) == {
        "report": {"summary": {"health_score": 95}},
        "markdown_report": "# DataPulse Report",
    }
    assert analyzed == [True]


def test_internal_analysis_error_is_not_exposed_or_logged(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    def fail_analysis(*_args: Any, **_kwargs: Any) -> AnalysisResult:
        raise RuntimeError("sensitive dataset contents")

    monkeypatch.setattr("api.main.analyze_datasets", fail_analysis)
    caplog.set_level(logging.ERROR, logger="api.main")

    response = TestClient(create_app()).post(ANALYZE_PATH, files=_files())

    assert response.status_code == 500
    assert response.json()["detail"] == "Analysis failed. Please try again."
    assert "sensitive dataset contents" not in response.text
    assert "sensitive dataset contents" not in caplog.text


def test_cors_origins_are_loaded_from_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv(
        "DATAPULSE_CORS_ORIGINS",
        "https://frontend.example, http://localhost:3000",
    )
    client = TestClient(create_app())

    response = client.options(
        ANALYZE_PATH,
        headers={
            "Origin": "https://frontend.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://frontend.example"


def test_localhost_cors_remains_enabled_by_default(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("DATAPULSE_CORS_ORIGINS", raising=False)

    response = TestClient(create_app()).options(
        ANALYZE_PATH,
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


ANALYZE_PATH = "/api/v1/analyze"
SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def _sample_csv_files() -> dict[str, tuple[str, bytes, str]]:
    return {
        "old_csv": (
            "../../customer` <img src=x onerror=alert(1)>.csv",
            (SAMPLE_DIR / "customers_v1.csv").read_bytes(),
            "text/csv",
        ),
        "new_csv": (
            "..\\customers_v2.csv",
            (SAMPLE_DIR / "customers_v2.csv").read_bytes(),
            "text/csv",
        ),
    }


def test_sample_csv_upload_runs_complete_analysis_and_returns_report(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("GEMINI_API_KEY", "")

    response = TestClient(create_app()).post(ANALYZE_PATH, files=_sample_csv_files())

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    payload = response.json()
    report = payload["report"]
    assert report["metadata"]["old_dataset"] == "customer` <img src=x onerror=alert(1)>.csv"
    assert report["metadata"]["new_dataset"] == "customers_v2.csv"
    assert report["datasets"]["old"]["row_count"] == 1000
    assert report["datasets"]["new"]["row_count"] == 1030
    assert report["findings"]["schema"]
    assert report["findings"]["quality"]
    assert report["findings"]["drift"]
    assert any(item["column"] == "age" for item in report["findings"]["quality"])
    assert report["health"]["score"] == report["summary"]["health_score"]
    assert report["summary"]["total_findings"] == sum(
        len(report["findings"][category])
        for category in ("schema", "quality", "drift", "other")
    )
    assert "# DataPulse Dataset Health & Change-Impact Report" in payload["markdown_report"]
    assert (
        "- **Old Dataset:** ``customer` <img src=x onerror=alert(1)>.csv``"
        in payload["markdown_report"]
    )
    assert "../../" not in payload["markdown_report"]
    assert "monthly_income" in payload["markdown_report"]


@pytest.mark.parametrize("file_type", ["py", "ipynb"])
def test_python_and_notebook_uploads_trace_columns_without_execution(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    file_type: str,
):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    marker = tmp_path / f"{file_type}-executed.txt"
    code = (
        "from pathlib import Path\n"
        f"Path({str(marker)!r}).write_text('executed')\n"
        "import pandas as pd\n"
        "df = pd.read_csv('customers.csv')\n"
        "selected = df['age']\n"
    )
    if file_type == "ipynb":
        code_content = json.dumps(
            {
                "cells": [
                    {
                        "cell_type": "code",
                        "metadata": {},
                        "execution_count": None,
                        "outputs": [],
                        "source": code.splitlines(keepends=True),
                    }
                ],
                "metadata": {},
                "nbformat": 4,
                "nbformat_minor": 5,
            }
        ).encode()
        filename = "consumer.ipynb"
        content_type = "application/json"
    else:
        code_content = code.encode()
        filename = "consumer.py"
        content_type = "text/x-python"

    files = _sample_csv_files()
    files["code_file"] = (filename, code_content, content_type)

    response = TestClient(create_app()).post(ANALYZE_PATH, files=files)

    assert response.status_code == 200
    report = response.json()["report"]
    assert report["metadata"]["code_sources"] == [filename]
    assert "age" in report["code_impact"]["affected_columns"]
    assert report["code_impact"]["total_references"] > 0
    assert any(item["column"] == "age" for item in report["code_impact"]["impacts"])
    assert not marker.exists()


def test_invalid_python_syntax_is_ignored_without_execution(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    marker = tmp_path / "invalid-syntax-executed.txt"
    code = (
        f"open({str(marker)!r}, 'w').write('executed')\n"
        "df['age']\n"
        "def incomplete(:\n"
        "    pass\n"
    )
    files = _sample_csv_files()
    files["code_file"] = ("consumer.py", code.encode(), "text/x-python")

    response = TestClient(create_app()).post(ANALYZE_PATH, files=files)

    assert response.status_code == 200
    assert response.json()["report"]["code_impact"]["impacts"] == []
    assert not marker.exists()


@pytest.mark.parametrize(
    "content",
    [b"", b"{not valid json", json.dumps({"metadata": {}}).encode()],
)
def test_empty_csv_and_malformed_notebook_uploads_return_validation_errors(
    content: bytes,
):
    files = _files()
    if content.startswith(b"{"):
        files["code_file"] = ("consumer.ipynb", content, "application/json")
    else:
        files["old_csv"] = ("empty.csv", content, "text/csv")

    response = TestClient(create_app()).post(ANALYZE_PATH, files=files)

    assert response.status_code == 422
    assert response.json()["detail"].startswith("Uploaded file content is invalid.")


def test_header_only_csv_datasets_return_a_valid_empty_profile():
    response = TestClient(create_app()).post(
        ANALYZE_PATH,
        files=_files(
            old_content=b"id,value\n",
            new_content=b"id,value\n",
        ),
    )

    assert response.status_code == 200
    report = response.json()["report"]
    assert report["datasets"]["old"]["row_count"] == 0
    assert report["datasets"]["new"]["row_count"] == 0


@pytest.mark.parametrize(
    ("setting", "value", "old_content"),
    [
        ("DATAPULSE_MAX_CSV_ROWS", "1", b"id,value\n1,10\n2,20\n"),
        ("DATAPULSE_MAX_CSV_CELLS", "1", b"id,value\n1,10\n"),
    ],
)
def test_configured_csv_shape_limits_return_generic_413(
    monkeypatch: pytest.MonkeyPatch,
    setting: str,
    value: str,
    old_content: bytes,
):
    monkeypatch.setenv(setting, value)
    response = TestClient(create_app()).post(
        ANALYZE_PATH,
        files=_files(old_content=old_content),
    )

    assert response.status_code == 413
    assert response.json()["detail"] == "CSV exceeds the configured analysis limits."
    assert response.headers["cache-control"] == "no-store"
    assert "10" not in response.text


@pytest.mark.parametrize(
    "old_content",
    [
        b"," * 1_100_000,
        b"value\n" + b"," * 1_100_000,
    ],
)
def test_overwide_csv_records_are_rejected_and_release_resources(
    monkeypatch: pytest.MonkeyPatch,
    old_content: bytes,
):
    monkeypatch.setenv("DATAPULSE_MAX_CONCURRENT_ANALYSES", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    created: list[Any] = []
    original = api_main.tempfile.SpooledTemporaryFile

    def tracked_spool(*args: Any, **kwargs: Any) -> Any:
        spool = original(*args, **kwargs)
        created.append(spool)
        return spool

    monkeypatch.setattr(api_main.tempfile, "SpooledTemporaryFile", tracked_spool)
    client = TestClient(create_app())

    response = client.post(
        ANALYZE_PATH,
        files=_files(old_content=old_content),
    )

    assert response.status_code == 422
    assert response.json()["detail"].startswith("Uploaded file content is invalid.")
    assert b"," * 100 not in response.content
    assert created and all(spool.closed for spool in created)

    valid_response = client.post(ANALYZE_PATH, files=_files())

    assert valid_response.status_code == 200
    assert all(spool.closed for spool in created)


def test_instance_rate_limit_returns_429_and_does_not_trust_forwarded_ip(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("DATAPULSE_RATE_LIMIT_REQUESTS", "2")
    monkeypatch.setenv("DATAPULSE_RATE_LIMIT_WINDOW_SECONDS", "60")
    monkeypatch.setattr("api.main.analyze_datasets", lambda *_args, **_kwargs: _result())
    client = TestClient(create_app())

    first = client.post(ANALYZE_PATH, files=_files(), headers={"X-Forwarded-For": "192.0.2.1"})
    second = client.post(ANALYZE_PATH, files=_files(), headers={"X-Forwarded-For": "198.51.100.2"})
    limited = client.post(ANALYZE_PATH, files=_files(), headers={"X-Forwarded-For": "203.0.113.3"})

    assert first.status_code == 200
    assert second.status_code == 200
    assert limited.status_code == 429
    assert 1 <= int(limited.headers["retry-after"]) <= 60
    assert limited.headers["cache-control"] == "no-store"


def test_backend_limits_are_environment_configurable_and_validated(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("DATAPULSE_MAX_UPLOAD_BYTES", "1048576")
    monkeypatch.setenv("DATAPULSE_MAX_CSV_ROWS", "2000")
    monkeypatch.setenv("DATAPULSE_MAX_CSV_CELLS", "8000")
    monkeypatch.setenv("DATAPULSE_RATE_LIMIT_REQUESTS", "12")
    monkeypatch.setenv("DATAPULSE_RATE_LIMIT_WINDOW_SECONDS", "90")
    monkeypatch.setenv("DATAPULSE_MAX_CONCURRENT_ANALYSES", "2")
    monkeypatch.setenv("DATAPULSE_UPLOAD_TIMEOUT_SECONDS", "180")

    settings = api_main._settings_from_env()

    assert settings.max_upload_bytes == 1024 * 1024
    assert settings.max_csv_rows == 2000
    assert settings.max_csv_cells == 8000
    assert settings.rate_limit_requests == 12
    assert settings.rate_limit_window_seconds == 90
    assert settings.max_concurrent_analyses == 2
    assert settings.upload_timeout_seconds == 180


def test_invalid_backend_limit_fails_app_creation(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATAPULSE_MAX_CONCURRENT_ANALYSES", "0")

    with pytest.raises(RuntimeError, match="DATAPULSE_MAX_CONCURRENT_ANALYSES"):
        create_app()


def test_concurrent_analysis_limit_returns_503_and_releases_slot(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("DATAPULSE_MAX_CONCURRENT_ANALYSES", "1")
    entered_analysis = threading.Event()
    release_analysis = threading.Event()

    def wait_for_release(*_args: Any, **_kwargs: Any) -> AnalysisResult:
        entered_analysis.set()
        release_analysis.wait(timeout=5)
        return _result()

    monkeypatch.setattr("api.main.analyze_datasets", wait_for_release)
    app = create_app()
    first_client = TestClient(app)
    second_client = TestClient(app)

    with ThreadPoolExecutor(max_workers=1) as executor:
        first_request = executor.submit(first_client.post, ANALYZE_PATH, files=_files())
        try:
            assert entered_analysis.wait(timeout=2)
            busy = second_client.post(ANALYZE_PATH, files=_files())
        finally:
            release_analysis.set()

        first_response = first_request.result(timeout=5)

    assert busy.status_code == 503
    assert busy.headers["retry-after"] == "1"
    assert first_response.status_code == 200

    after_release = second_client.post(ANALYZE_PATH, files=_files())
    assert after_release.status_code == 200


def test_upload_timeout_returns_408_and_closes_request_spool(
    monkeypatch: pytest.MonkeyPatch,
):
    settings = replace(api_main._settings_from_env(), upload_timeout_seconds=0.01)
    created: list[Any] = []
    original = api_main.tempfile.SpooledTemporaryFile

    def tracked_spool(*args: Any, **kwargs: Any) -> Any:
        spool = original(*args, **kwargs)
        created.append(spool)
        return spool

    monkeypatch.setattr(api_main.tempfile, "SpooledTemporaryFile", tracked_spool)
    middleware = api_main._RequestBodyLimitMiddleware(
        lambda *_args: pytest.fail("downstream app must not run after upload timeout"),
        settings=settings,
    )
    status_code, response_body = _post_without_content_length(
        middleware,
        [b"multipart body"],
        receive_delay=0.05,
    )

    assert status_code == 408
    assert json.loads(response_body)["detail"] == "Upload did not complete before the timeout."
    assert created and all(spool.closed for spool in created)


def test_malformed_multipart_upload_returns_generic_error_and_closes_spools(
    monkeypatch: pytest.MonkeyPatch,
):
    created: list[Any] = []
    original = api_main.tempfile.SpooledTemporaryFile

    def tracked_spool(*args: Any, **kwargs: Any) -> Any:
        spool = original(*args, **kwargs)
        created.append(spool)
        return spool

    monkeypatch.setattr(api_main.tempfile, "SpooledTemporaryFile", tracked_spool)
    response = TestClient(create_app()).post(
        ANALYZE_PATH,
        content=(
            b'--broken\r\nContent-Disposition: form-data; name="old_csv"; filename="old.csv"\r\n'
            b"Content-Type: text/csv\r\n\r\nid,value\n1,10\n--broken"
        ),
        headers={"Content-Type": "multipart/form-data; boundary=broken"},
    )

    assert response.status_code in {400, 422}
    assert response.headers["cache-control"] == "no-store"
    assert created and all(spool.closed for spool in created)
    assert "id,value" not in response.text
