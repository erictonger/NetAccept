"""历史项目反向回放（博客第八节阶段 1 的质量门槛）。

把历史项目画像喂给规则引擎，将生成的适用清单与当年验收报告实际包含的
Check ID 集合比对，输出覆盖率、缺失项（模型缺口）与多余项，
在写执行器之前以最低成本暴露规则 / 字典缺口。
"""
from __future__ import annotations

from pathlib import Path

from .planner import build_plan
from .profile import load_profile


def load_expected(path: str | Path) -> set[str]:
    ids: set[str] = set()
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        # 支持 "CHECK-ID,说明..." 的 CSV 形式
        ids.add(line.split(",")[0].strip())
    return ids


def replay(profile_path: str | Path, expected_path: str | Path) -> dict:
    profile = load_profile(profile_path)
    plan = build_plan(profile)
    expected = load_expected(expected_path)

    applicable = {i.check_id for i in plan.instances if i.status.value != "N_A"}
    na = {i.check_id for i in plan.instances if i.status.value == "N_A"}

    matched = expected & applicable
    missing = sorted(expected - applicable)
    extra = sorted(applicable - expected)
    coverage = len(matched) / len(expected) if expected else 0.0

    return {
        "site": profile.site_code,
        "expected_count": sorted(expected),
        "applicable": sorted(applicable),
        "na": sorted(na),
        "matched": sorted(matched),
        "missing": missing,
        "extra": extra,
        "coverage_rate": round(coverage, 4),
        "threshold": 0.8,
        "passed_gate": coverage >= 0.8,
    }
