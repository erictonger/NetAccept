"""加载随包发布的字典 / 规则 / 画像字段数据。"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from .models import CheckDef

DATA_DIR = Path(__file__).parent / "data"


def _read_yaml(name: str) -> dict[str, Any]:
    with (DATA_DIR / name).open(encoding="utf-8") as f:
        return yaml.safe_load(f)


@lru_cache(maxsize=1)
def load_checks() -> dict[str, CheckDef]:
    data = _read_yaml("checks.yaml")
    checks = [CheckDef.from_dict(c) for c in data["checks"]]
    return {c.id: c for c in checks}


@lru_cache(maxsize=1)
def load_rules() -> list[dict[str, Any]]:
    return _read_yaml("rules.yaml")["rules"]


@lru_cache(maxsize=1)
def load_profile_fields() -> list[dict[str, Any]]:
    return _read_yaml("profile_fields.yaml")["fields"]


def category_stats() -> list[dict[str, Any]]:
    """返回与博客第七节一致的分类统计。"""
    checks = list(load_checks().values())
    stats: dict[str, dict[str, int]] = {}
    for c in checks:
        row = stats.setdefault(c.category_l1, {"total": 0, "p0": 0})
        row["total"] += 1
        if c.priority == "P0":
            row["p0"] += 1
    order = ["高可用", "基础检查", "DNS", "业务测试", "割接准备",
             "安全与路由", "SD-WAN", "无线", "接入控制"]
    out = [{"category": k, **stats[k]} for k in order if k in stats]
    total = sum(r["total"] for r in out)
    p0 = sum(r["p0"] for r in out)
    return out + [{"category": "合计", "total": total, "p0": p0}]
