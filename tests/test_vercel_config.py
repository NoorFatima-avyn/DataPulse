"""Vercel Services configuration tests."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def test_services_use_repository_roots_and_preserve_api_route_order():
    config: dict[str, Any] = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
    services = config["services"]
    rewrites = config["rewrites"]

    assert services["frontend"] == {"root": "frontend/", "framework": "nextjs"}
    assert services["backend"] == {
        "root": "./",
        "framework": "fastapi",
        "entrypoint": "api.main:app",
    }
    assert (ROOT / "requirements.txt").is_file()
    assert (ROOT / ".python-version").read_text(encoding="utf-8").strip() == "3.12"
    assert [rewrite["source"] for rewrite in rewrites] == ["/api/(.*)", "/(.*)"]
    assert [rewrite["destination"]["service"] for rewrite in rewrites] == [
        "backend",
        "frontend",
    ]
