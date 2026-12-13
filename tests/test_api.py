"""HTTP tests for the FastAPI backend."""
from __future__ import annotations

import asyncio
import json
import logging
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

    def inspect_inputs(old_csv: Any, new_csv: Any, code_file: Any = None) -> AnalysisResult:
        assert old_csv.read() == old_content
        assert new_csv.read() == new_content
        old_csv.seek(0)
        new_csv.seek(0)
        received.append(True)
        return real_analyze_datasets(old_csv, new_csv, code_file)

    monkeypatch.setattr("api.main.analyze_datasets", inspect_inputs)
    return received


def _post_without_content_length(app: Any, chunks: list[bytes]) -> tuple[int, bytes]:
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


def test_analyze_returns_structured_report_and_markdown(monkeypatch: pytest.MonkeyPatch):
    seen: list[tuple[str, str, Any]] = []

    def fake_analyze(old_csv: Any, new_csv: Any, code_file: Any = None) -> AnalysisResult:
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

    def fake_analyze(_old_csv: Any, _new_csv: Any, code_file: Any = None) -> AnalysisResult:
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


ANALYZE_PATH = "/api/v1/analyze"
