"""核心数据模型：检查定义、站点画像、计划实例、执行结果与证据。"""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum
import hashlib
import json
from pathlib import Path
from typing import Any


class ExecutionMode(str, enum.Enum):
    AUTO = "AUTO"
    SEMI = "SEMI"
    MANUAL = "MANUAL"


class CheckStatus(str, enum.Enum):
    PENDING = "PENDING"        # 已生成实例，尚未执行
    RUNNING = "RUNNING"
    PASS = "PASS"
    WARNING = "PASS_WITH_WARNING"
    FAIL = "FAIL"
    NA = "N_A"                 # 显式不适用（带原因）
    INCOMPLETE = "INCOMPLETE"  # 存在未完成的人工/半自动任务

    @property
    def is_terminal(self) -> bool:
        return self in {CheckStatus.PASS, CheckStatus.WARNING,
                        CheckStatus.FAIL, CheckStatus.NA}


def _now() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@dataclasses.dataclass
class CheckDef:
    """字典中的一条标准检查（接近执行器规格）。"""
    id: str
    category_l1: str
    category_l2: str
    title: str
    purpose: str = ""
    applies_when: str = ""
    target: str = ""
    params: str = ""
    method: str = ""
    expected: str = ""
    evidence_required: str = ""
    mode: str = "AUTO"
    priority: str = "P2"
    standard_status: str = "已纳入"
    layer: str = "L2"
    collector: str | None = None
    note: str = ""
    seen_in_archetypes: list[str] = dataclasses.field(default_factory=list)
    raw: dict[str, Any] = dataclasses.field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "CheckDef":
        known = {f.name for f in dataclasses.fields(cls)}
        kwargs = {k: v for k, v in d.items() if k in known and k != "raw"}
        kwargs["raw"] = d
        return cls(**kwargs)


@dataclasses.dataclass
class Evidence:
    """一条证据：原始命令输出 / API JSON / 照片 / 探测日志等。"""
    kind: str                      # cli_output | api_json | photo | probe_log | note | config
    title: str
    path: str | None = None        # 相对 run 目录的路径
    content: str | None = None     # 内联文本（落盘后回填 path）
    source: str = ""
    created_at: str = dataclasses.field(default_factory=_now)
    sha256: str | None = None

    def save(self, run_dir: Path, instance_id: str) -> "Evidence":
        """把内联内容写入 ``run_dir/evidence/<instance_id>/`` 并记录相对路径与哈希。"""
        if self.content is None:
            return self
        ev_dir = run_dir / "evidence" / re_sub(instance_id)
        ev_dir.mkdir(parents=True, exist_ok=True)
        fname = f"{dt.datetime.now().strftime('%H%M%S')}-{re_sub(self.title)}.txt"
        fpath = ev_dir / fname
        fpath.write_text(self.content, encoding="utf-8")
        self.path = str(fpath.relative_to(run_dir))
        self.sha256 = hashlib.sha256(self.content.encode("utf-8")).hexdigest()[:16]
        self.content = None
        return self


def re_sub(text: str) -> str:
    import re
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fa5_-]+", "_", text)[:60] or "evidence"


@dataclasses.dataclass
class CheckInstance:
    """一条检查在具体站点上的执行实例（模板 × 画像参数展开后的结果）。"""
    instance_id: str
    check_id: str
    title: str
    category_l1: str
    category_l2: str
    layer: str
    mode: str
    priority: str
    params: dict[str, Any] = dataclasses.field(default_factory=dict)
    status: CheckStatus = CheckStatus.PENDING
    rule_id: str = ""
    na_reason: str = ""
    expected: str = ""
    measured: str = ""
    detail: dict[str, Any] = dataclasses.field(default_factory=dict)
    evidence: list[Evidence] = dataclasses.field(default_factory=list)
    started_at: str | None = None
    finished_at: str | None = None
    assignee: str = ""
    conclusion_note: str = ""

    def add_evidence(self, ev: Evidence) -> None:
        self.evidence.append(ev)

    def to_dict(self, audience: str = "internal") -> dict[str, Any]:
        """序列化；customer 视角剔除内部字段、参数与原始证据。"""
        if audience == "customer":
            # 外发投影：只保留服务结果与达标结论，剔除任何可回溯到内部字典的
            # 检查编码 / 规则 / 参数 / 证据路径（instance_id 形如 WLAN-002@F2，也不外发）。
            return {
                "category": self.category_l1,
                "item": self.title,
                "status": self.status.value if isinstance(self.status, CheckStatus) else self.status,
                "result": self.measured or self.conclusion_note,
                "note": self.conclusion_note,
            }
        return {
            "instance_id": self.instance_id,
            "check_id": self.check_id,
            "title": self.title,
            "category_l1": self.category_l1,
            "category_l2": self.category_l2,
            "layer": self.layer,
            "mode": self.mode,
            "priority": self.priority,
            "rule_id": self.rule_id,
            "params": self.params,
            "status": self.status.value if isinstance(self.status, CheckStatus) else self.status,
            "na_reason": self.na_reason,
            "expected": self.expected,
            "measured": self.measured,
            "detail": self.detail,
            "conclusion_note": self.conclusion_note,
            "assignee": self.assignee,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "evidence": [dataclasses.asdict(e) for e in self.evidence],
        }


@dataclasses.dataclass
class SiteProfile:
    """站点画像：原始字段 + 派生计数。"""
    data: dict[str, Any]

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def __getitem__(self, key: str) -> Any:
        return self.data[key]

    @property
    def site_code(self) -> str:
        return str(self.data.get("site_code", "UNKNOWN-SITE"))

    def context(self) -> dict[str, Any]:
        """规则求值上下文：原始字段 + 派生计数 + 常用默认值。"""
        ctx = dict(self.data)
        inv = self.data.get("device_inventory") or []
        ctx.setdefault("device_count", sum(int(d.get("count", 1)) for d in inv))
        ctx["ssid_count"] = len(self.data.get("ssids") or [])
        ctx["business_flow_count"] = len(self.data.get("business_flows") or [])
        ctx["critical_app_count"] = len(self.data.get("critical_applications") or [])
        ctx["dns_server_count"] = len(self.data.get("dns_servers") or [])
        # 规则里大量使用布尔开关，缺省一律按 false 处理，避免 KeyError
        for key in (
            "has_firewall", "firewall_ha", "has_intsw", "redundant_link",
            "failover_test_required", "observability_required", "baseline_required",
            "has_wlan", "rssi_test_required", "roaming_required", "heatmap_required",
            "has_sdwan", "sdwan_on_firewall", "spoke_interconnect_required",
            "sla_policy_required", "has_vpn", "dns_test_required",
            "path_validation_required", "geoip_required", "ping_required",
            "wired_dot1x", "guest_network", "special_egress_policy",
            "internet_access_required", "rate_limit_required",
            "remote_access_mapping_required", "rack_photo_required",
            "cutover_required", "migration",
        ):
            ctx.setdefault(key, False)
        # 冗余模式缺省 none
        for key in ("csw_redundancy", "dsw_redundancy", "intsw_redundancy"):
            ctx.setdefault(key, "none")
        ctx.setdefault("spoke_count", 0)
        ctx.setdefault("wan_count", len(self.data.get("wan_links") or []))
        return ctx


@dataclasses.dataclass
class RunResult:
    site: SiteProfile
    instances: list[CheckInstance]
    generated_at: str = dataclasses.field(default_factory=_now)
    framework_version: str = "0.2.0"
    connector: str = "mock"

    # ---- 统计 ----
    def counts(self) -> dict[str, int]:
        c = {s.value: 0 for s in CheckStatus}
        for ins in self.instances:
            status = ins.status.value if isinstance(ins.status, CheckStatus) else ins.status
            c[status] = c.get(status, 0) + 1
        c["total"] = len(self.instances)
        return c

    def overall(self) -> CheckStatus:
        statuses = [i.status for i in self.instances]
        if any(s == CheckStatus.FAIL for s in statuses):
            return CheckStatus.FAIL
        if any(s == CheckStatus.WARNING for s in statuses):
            return CheckStatus.WARNING
        pending = {CheckStatus.PENDING, CheckStatus.RUNNING}
        if any(s in pending for s in statuses):
            return CheckStatus.INCOMPLETE
        if any(s == CheckStatus.INCOMPLETE for s in statuses):
            return CheckStatus.INCOMPLETE
        return CheckStatus.PASS

    def to_dict(self, audience: str = "internal") -> dict[str, Any]:
        instances = self.instances
        if audience == "customer":
            # 客户投影不含 N/A 行（其判定原因引用内部规则与检查编码）
            instances = [i for i in instances if i.status != CheckStatus.NA]
        return {
            "framework": "netaccept",
            "framework_version": self.framework_version,
            "generated_at": self.generated_at,
            "connector": self.connector,
            "site": {
                "site_code": self.site.site_code,
                "tenant_name": self.site.get("tenant_name"),
                "region": self.site.get("region"),
            },
            "overall": self.overall().value,
            "counts": self.counts(),
            "instances": [i.to_dict(audience) for i in instances],
        }

    def dump_json(self, path: str | Path, audience: str = "internal") -> Path:
        path = Path(path)
        path.write_text(json.dumps(self.to_dict(audience), ensure_ascii=False, indent=2),
                        encoding="utf-8")
        return path
