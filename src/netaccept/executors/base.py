"""执行器公共类型。"""
from __future__ import annotations

import dataclasses
from typing import Any

from ..models import CheckStatus


@dataclasses.dataclass
class Verdict:
    status: CheckStatus
    measured: str
    expected: str
    raw: str
    detail: dict[str, Any] = dataclasses.field(default_factory=dict)
    evidence_kind: str = "cli_output"
    evidence_title: str = "采集原始输出"

    @staticmethod
    def pass_(measured: str, expected: str, raw: str, **detail: Any) -> "Verdict":
        return Verdict(CheckStatus.PASS, measured, expected, raw, detail)

    @staticmethod
    def warning(measured: str, expected: str, raw: str, **detail: Any) -> "Verdict":
        return Verdict(CheckStatus.WARNING, measured, expected, raw, detail)

    @staticmethod
    def fail(measured: str, expected: str, raw: str, **detail: Any) -> "Verdict":
        return Verdict(CheckStatus.FAIL, measured, expected, raw, detail)
