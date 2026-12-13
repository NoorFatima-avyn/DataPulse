"""FastAPI HTTP interface for DataPulse analysis."""
from __future__ import annotations

import asyncio
import logging
import math
import os
import tempfile
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

import anyio
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from datapulse.loader import (
    MAX_CSV_CELLS,
    MAX_CSV_ROWS,
    DataLoadError,
    DataLoadLimitError,
)

from .analysis import AnalysisResult, analyze_datasets

logger = logging.getLogger(__name__)

ANALYZE_PATH = "/api/v1/analyze"
DEFAULT_MAX_UPLOAD_BYTES = 4 * 1024 * 1024
MAX_CONFIGURABLE_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_UPLOAD_BYTES_ENV = "DATAPULSE_MAX_UPLOAD_BYTES"
CORS_ORIGINS_ENV = "DATAPULSE_CORS_ORIGINS"
DEFAULT_RATE_LIMIT_REQUESTS = 30
DEFAULT_RATE_LIMIT_WINDOW_SECONDS = 60
DEFAULT_MAX_CONCURRENT_ANALYSES = 1
DEFAULT_UPLOAD_TIMEOUT_SECONDS = 120


@dataclass(frozen=True)
class _ApiSettings:
    max_upload_bytes: int
    max_csv_rows: int
    max_csv_cells: int
    rate_limit_requests: int
    rate_limit_window_seconds: int
    max_concurrent_analyses: int
    upload_timeout_seconds: int
    cors_origins: tuple[str, ...]


def _int_setting(name: str, default: int, minimum: int, maximum: int) -> int:
    raw_value = os.getenv(name)
    if raw_value is None or not raw_value.strip():
        return default
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer between {minimum} and {maximum}.") from exc
    if value < minimum or value > maximum:
        raise RuntimeError(f"{name} must be an integer between {minimum} and {maximum}.")
    return value


def _cors_origins() -> tuple[str, ...]:
    configured = os.getenv(CORS_ORIGINS_ENV)
    if not configured or not configured.strip():
        if os.getenv("VERCEL") == "1":
            raise RuntimeError(f"{CORS_ORIGINS_ENV} must be set in the Vercel environment.")
        configured = "http://localhost:3000"
    return tuple(origin.strip() for origin in configured.split(",") if origin.strip())


def _settings_from_env() -> _ApiSettings:
    return _ApiSettings(
        max_upload_bytes=_int_setting(
            MAX_UPLOAD_BYTES_ENV,
            DEFAULT_MAX_UPLOAD_BYTES,
            1,
            MAX_CONFIGURABLE_UPLOAD_BYTES,
        ),
        max_csv_rows=_int_setting("DATAPULSE_MAX_CSV_ROWS", MAX_CSV_ROWS, 1, 1_000_000),
        max_csv_cells=_int_setting("DATAPULSE_MAX_CSV_CELLS", MAX_CSV_CELLS, 1, 2_000_000),
        rate_limit_requests=_int_setting(
            "DATAPULSE_RATE_LIMIT_REQUESTS",
            DEFAULT_RATE_LIMIT_REQUESTS,
            1,
            600,
        ),
        rate_limit_window_seconds=_int_setting(
            "DATAPULSE_RATE_LIMIT_WINDOW_SECONDS",
            DEFAULT_RATE_LIMIT_WINDOW_SECONDS,
            1,
            3600,
        ),
        max_concurrent_analyses=_int_setting(
            "DATAPULSE_MAX_CONCURRENT_ANALYSES",
            DEFAULT_MAX_CONCURRENT_ANALYSES,
            1,
            4,
        ),
        upload_timeout_seconds=_int_setting(
            "DATAPULSE_UPLOAD_TIMEOUT_SECONDS",
            DEFAULT_UPLOAD_TIMEOUT_SECONDS,
            1,
            600,
        ),
        cors_origins=_cors_origins(),
    )


class _SlidingWindowRateLimiter:
    """Apply a process-local request budget without trusting proxy headers."""

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: deque[float] = deque()
        self._lock = threading.Lock()

    def check(self) -> int | None:
        with self._lock:
            now = time.monotonic()
            while self._requests and now - self._requests[0] >= self.window_seconds:
                self._requests.popleft()
            if len(self._requests) >= self.max_requests:
                return max(1, math.ceil(self.window_seconds - (now - self._requests[0])))
            self._requests.append(now)
        return None


class _NamedUpload:
    """Expose a sanitized upload filename alongside its seekable stream."""

    def __init__(self, upload: UploadFile, filename: str) -> None:
        self.name = filename
        self._file = upload.file

    def read(self, size: int = -1) -> bytes:
        return self._file.read(size)

    def seek(self, offset: int, whence: int = 0) -> int:
        return self._file.seek(offset, whence)


class _RequestBodyLimitMiddleware:
    def __init__(self, app: ASGIApp, settings: _ApiSettings | None = None) -> None:
        self.app = app
        self.settings = settings or _settings_from_env()
        self.rate_limiter = _SlidingWindowRateLimiter(
            self.settings.rate_limit_requests,
            self.settings.rate_limit_window_seconds,
        )
        self.analysis_slots = threading.BoundedSemaphore(
            self.settings.max_concurrent_analyses,
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or scope["path"] != ANALYZE_PATH
        ):
            await self.app(scope, receive, send)
            return

        async def send_no_store(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                headers = [
                    (name, value)
                    for name, value in message.get("headers", [])
                    if name.lower() != b"cache-control"
                ]
                headers.append((b"cache-control", b"no-store"))
                message = {**message, "headers": headers}
            await send(message)

        async def reject(
            status_code: int,
            detail: str,
            *,
            retry_after: int | None = None,
        ) -> None:
            headers = {"Cache-Control": "no-store"}
            if retry_after is not None:
                headers["Retry-After"] = str(retry_after)
            response = JSONResponse(
                status_code=status_code,
                content={"detail": detail},
                headers=headers,
            )
            await response(scope, receive, send)

        retry_after = self.rate_limiter.check()
        if retry_after is not None:
            await reject(
                429,
                "Analysis rate limit reached. Please retry later.",
                retry_after=retry_after,
            )
            return

        if not self.analysis_slots.acquire(blocking=False):
            await reject(
                503,
                "Analysis service is busy. Please retry shortly.",
                retry_after=1,
            )
            return

        try:
            max_bytes = self.settings.max_upload_bytes
            content_length = Headers(scope=scope).get("content-length")
            if content_length is not None:
                try:
                    request_size = int(content_length)
                except ValueError:
                    await reject(400, "Invalid Content-Length header.")
                    return

                if request_size < 0:
                    await reject(400, "Invalid Content-Length header.")
                    return
                if request_size > max_bytes:
                    await reject(413, "Request body exceeds the configured limit.")
                    return

            deadline = time.monotonic() + self.settings.upload_timeout_seconds
            with tempfile.SpooledTemporaryFile(max_size=min(max_bytes, 1024 * 1024)) as body:
                total_size = 0
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        await reject(408, "Upload did not complete before the timeout.")
                        return
                    try:
                        message = await asyncio.wait_for(receive(), timeout=remaining)
                    except asyncio.TimeoutError:
                        await reject(408, "Upload did not complete before the timeout.")
                        return

                    if message["type"] == "http.disconnect":
                        return

                    chunk = message.get("body", b"")
                    total_size += len(chunk)
                    if total_size > max_bytes:
                        await reject(413, "Request body exceeds the configured limit.")
                        return

                    await anyio.to_thread.run_sync(body.write, chunk)
                    if not message.get("more_body", False):
                        break

                await anyio.to_thread.run_sync(body.seek, 0)
                replay_complete = False

                async def replay_receive() -> dict[str, Any]:
                    nonlocal replay_complete
                    if replay_complete:
                        return await receive()
                    if total_size == 0:
                        replay_complete = True
                        return {"type": "http.request", "body": b"", "more_body": False}
                    chunk = await anyio.to_thread.run_sync(body.read, 64 * 1024)
                    more_body = body.tell() < total_size
                    replay_complete = not more_body
                    return {
                        "type": "http.request",
                        "body": chunk,
                        "more_body": more_body,
                    }

                await self.app(scope, replay_receive, send_no_store)
        finally:
            self.analysis_slots.release()


def _safe_filename(upload: UploadFile) -> str | None:
    supplied = upload.filename
    if not supplied:
        return None
    filename = PurePosixPath(supplied.replace("\\", "/")).name
    return filename if filename not in {"", ".", ".."} else None


def _upload_size(upload: UploadFile) -> int:
    if upload.size is not None:
        if upload.size < 0:
            raise HTTPException(status_code=400, detail="Unable to inspect uploaded file size.")
        return upload.size

    stream = upload.file
    try:
        position = stream.tell()
        stream.seek(0, os.SEEK_END)
        size = stream.tell()
        stream.seek(position, os.SEEK_SET)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Unable to inspect uploaded file size.") from exc
    return size


def _validate_extensions(
    old_csv: UploadFile,
    new_csv: UploadFile,
    code_file: UploadFile | None,
) -> tuple[str, str, str | None]:
    old_name = _safe_filename(old_csv)
    new_name = _safe_filename(new_csv)
    code_name = _safe_filename(code_file) if code_file is not None else None

    if old_name is None or PurePosixPath(old_name).suffix.lower() != ".csv":
        raise HTTPException(status_code=415, detail="old_csv must be a .csv file.")
    if new_name is None or PurePosixPath(new_name).suffix.lower() != ".csv":
        raise HTTPException(status_code=415, detail="new_csv must be a .csv file.")
    if code_file is not None and (
        code_name is None or PurePosixPath(code_name).suffix.lower() not in {".py", ".ipynb"}
    ):
        raise HTTPException(
            status_code=415,
            detail="code_file must be a .py or .ipynb file.",
        )

    return old_name, new_name, code_name


def create_app() -> FastAPI:
    """Create the API application using environment-based CORS configuration."""
    settings = _settings_from_env()
    app = FastAPI(title="DataPulse API", version="1.0.0")
    app.add_middleware(
        _RequestBodyLimitMiddleware,
        settings=settings,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.get("/api/v1/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post(ANALYZE_PATH)
    def analyze(
        old_csv: UploadFile = File(...),
        new_csv: UploadFile = File(...),
        code_file: UploadFile | None = File(default=None),
    ) -> dict[str, Any]:
        uploads = [old_csv, new_csv]
        if code_file is not None:
            uploads.append(code_file)

        try:
            max_bytes = settings.max_upload_bytes
            old_name, new_name, code_name = _validate_extensions(old_csv, new_csv, code_file)

            total_size = sum(_upload_size(upload) for upload in uploads)
            if total_size > max_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=f"Combined uploaded files exceed the {max_bytes}-byte limit.",
                )

            older_input = _NamedUpload(old_csv, old_name)
            newer_input = _NamedUpload(new_csv, new_name)
            code_input = (
                _NamedUpload(code_file, code_name)
                if code_file is not None and code_name is not None
                else None
            )
            try:
                result: AnalysisResult = analyze_datasets(
                    older_input,
                    newer_input,
                    code_input,
                    max_csv_rows=settings.max_csv_rows,
                    max_csv_cells=settings.max_csv_cells,
                )
            except DataLoadLimitError:
                raise HTTPException(
                    status_code=413,
                    detail="CSV exceeds the configured analysis limits.",
                ) from None
            except DataLoadError:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        "Uploaded file content is invalid. Check CSV structure, UTF-8 encoding, "
                        "and notebook JSON."
                    ),
                ) from None
            except Exception as exc:
                logger.error("Analysis failed (%s).", type(exc).__name__)
                raise HTTPException(
                    status_code=500,
                    detail="Analysis failed. Please try again.",
                ) from None

            return {
                "report": result.report,
                "markdown_report": result.markdown_report,
            }
        finally:
            for upload in uploads:
                try:
                    upload.file.close()
                except OSError:
                    logger.warning("Unable to close an uploaded temporary file.")

    return app


app = create_app()
