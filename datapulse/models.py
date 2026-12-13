"""Shared data contract. Engine (analyzers) and UI both depend on this file.
Change it only through a reviewed PR, because both teammates build against it."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class Severity(str, Enum):
    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"


@dataclass
class CodeReference:
    """A place in the user's code that touches an affected column."""
    line: int
    snippet: str


@dataclass
class Finding:
    category: str                      # "schema" | "quality" | "drift"
    severity: Severity
    title: str                         # short headline
    detail: str                        # one sentence with numbers
    column: Optional[str] = None       # None = dataset-level finding
    old_value: Any = None
    new_value: Any = None
    code_refs: list[CodeReference] = field(default_factory=list)
    explanation: Optional[str] = None  # plain-language text from explain.py
    recommended_action: Optional[str] = None
