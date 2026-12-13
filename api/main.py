"""FastAPI HTTP interface for DataPulse analysis."""
from __future__ import annotations

import logging
import os
import tempfile
from pathlib import PurePosixPath
from typing import Any

import anyio
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from datapulse.loader import MAX_FILE_SIZE_BYTES, DataLoadError

from .analysis import AnalysisResult, analyze_datasets

logger = logging.getLogger(__name__)

ANALYZE_PATH = "/api/v1/analyze"
DEFAULT_MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_UPLOAD_BYTES_ENV = "DATAPULSE_MAX_UPLOAD_BYTES"
CORS_ORIGINS_ENV = "DATAPULSE_CORS_ORIGINS"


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
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or scope["path"] != ANALYZE_PATH
        ):
            await self.app(scope, receive, send)
            return

        try:
            max_bytes = _max_upload_bytes()
        except RuntimeError:
            logger.error("Invalid upload-size configuration.")
            response = JSONResponse(
                status_code=500,
                content={"detail": "Upload-size configuration is invalid."},
            )
            await response(scope, receive, send)
            return

        content_length = Headers(scope=scope).get("content-length")
        if content_length is not None:
            try:
                request_size = int(content_length)
            except ValueError:
                response = JSONResponse(
                    status_code=400,
                    content={"detail": "Invalid Content-Length header."},
                )
                await response(scope, receive, send)
                return

            if request_size < 0:
                response = JSONResponse(
                    status_code=400,
                    content={"detail": "Invalid Content-Length header."},
                )
                await response(scope, receive, send)
                return
            if request_size > max_bytes:
                response = JSONResponse(
                    status_code=413,
                    content={"detail": f"Request body exceeds the {max_bytes}-byte limit."},
                )
                await response(scope, receive, send)
                return

        with tempfile.SpooledTemporaryFile(max_size=min(max_bytes, 1024 * 1024)) as body:
            total_size = 0
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return

                chunk = message.get("body", b"")
                total_size += len(chunk)
                if total_size > max_bytes:
                    response = JSONResponse(
                        status_code=413,
                        content={"detail": f"Request body exceeds the {max_bytes}-byte limit."},
                    )
                    await response(scope, receive, send)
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

            await self.app(scope, replay_receive, send)


def _max_upload_bytes() -> int:
    raw_value = os.getenv(MAX_UPLOAD_BYTES_ENV)
    if raw_value is None or not raw_value.strip():
        return DEFAULT_MAX_UPLOAD_BYTES

    try:
        limit = int(raw_value)
    except ValueError as exc:
        raise RuntimeError(f"{MAX_UPLOAD_BYTES_ENV} must be a positive integer.") from exc

    if limit < 1 or limit > MAX_FILE_SIZE_BYTES:
        raise RuntimeError(
            f"{MAX_UPLOAD_BYTES_ENV} must be between 1 and {MAX_FILE_SIZE_BYTES} bytes."
        )
    return limit


def _cors_origins() -> list[str]:
    configured = os.getenv(CORS_ORIGINS_ENV, "http://localhost:3000")
    return [origin.strip() for origin in configured.split(",") if origin.strip()]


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
    app = FastAPI(title="DataPulse API", version="1.0.0")
    app.add_middleware(
        _RequestBodyLimitMiddleware,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins(),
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
            max_bytes = _max_upload_bytes()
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
                result: AnalysisResult = analyze_datasets(older_input, newer_input, code_input)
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
