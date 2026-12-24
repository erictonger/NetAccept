"""NetAccept — 网络建设后验收的标准化与自动化框架。

把交付团队的验收经验沉淀为「检查字典 + 站点画像 + 生成规则」三件套，
由规则引擎推导验收清单，分级执行（AUTO / SEMI / MANUAL），证据闭环并生成报告。
"""

__version__ = "0.2.0"

from .models import (
    CheckDef,
    CheckInstance,
    CheckStatus,
    ExecutionMode,
    Evidence,
    RunResult,
    SiteProfile,
)
from .profile import load_profile
from .planner import Plan, build_plan

__all__ = [
    "__version__",
    "CheckDef",
    "CheckInstance",
    "CheckStatus",
    "ExecutionMode",
    "Evidence",
    "RunResult",
    "SiteProfile",
    "load_profile",
    "Plan",
    "build_plan",
]
