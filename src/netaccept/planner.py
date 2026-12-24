"""清单生成：字典（模板）× 画像（事实）× 规则（匹配/展开）→ 验收计划。

关键设计（对应博客第 5.1 节）：
- N/A 不是删除，而是带原因的显式状态；
- 一个模板可按维度展开成 N 个实例（区域 × SSID、业务流、隧道 peer …）；
- 每条实例都记录由哪条规则生成，保证可解释、可审计。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .catalog import load_checks, load_rules
from .expr import ExpressionError, evaluate
from .models import CheckInstance, CheckStatus, SiteProfile


def _slug(value: Any) -> str:
    text = str(value)
    text = re.sub(r"[^0-9A-Za-z\u4e00-\u9fa5_-]+", "_", text)
    return text.strip("_")[:48] or "x"


def _identity(params: dict[str, Any]) -> str:
    """从展开参数中挑一个稳定的实例身份后缀。"""
    for key in ("flow_id", "tunnel", "peer", "name", "ssid", "area", "role",
                "dns_server", "isp", "wan_id", "app", "policy_id", "path",
                "cabinet", "port", "pair", "target"):
        if params.get(key) not in (None, ""):
            combo = []
            if key in ("ssid",) and params.get("area"):
                combo.append(str(params["area"]))
            if key == "pair" and params.get("source"):
                combo = [str(params.get("source")), str(params.get("destination"))]
            combo.append(str(params[key]))
            return _slug("__".join(combo))
    return _slug("_".join(f"{k}-{v}" for k, v in list(params.items())[:3])) or "all"


def expand_params(kind: str, profile: SiteProfile) -> list[dict[str, Any]]:
    """按展开维度把一个模板展开为多组运行参数。"""
    d = profile.data

    if kind == "single":
        return [{}]

    if kind == "role":
        inv = d.get("device_inventory") or []
        roles: dict[str, dict[str, Any]] = {}
        for dev in inv:
            role = dev.get("role", "UNKNOWN")
            bucket = roles.setdefault(role, {"role": role, "devices": [], "count": 0})
            bucket["devices"].append(dev.get("ip") or dev.get("name") or role)
            bucket["count"] += int(dev.get("count", 1))
        if not roles:
            return [{"role": "ALL"}]
        return list(roles.values())

    if kind == "cabinet":
        racks = d.get("racks") or []
        if racks:
            return [{"cabinet": r.get("name") or r.get("id") or f"RACK-{i+1}",
                     "room": r.get("room", "")} for i, r in enumerate(racks)]
        areas = d.get("wireless_areas") or []
        return [{"cabinet": f"机柜-{i+1}", "room": a if isinstance(a, str) else a.get("name", "")}
                for i, a in enumerate(areas)] or [{"cabinet": "默认机柜"}]

    if kind == "wan_link":
        links = d.get("wan_links") or []
        if links:
            return [{"wan_id": l.get("id") or f"WAN-{i+1}",
                     "isp": l.get("isp", ""), "role": l.get("role", ""),
                     "bandwidth_mbps": l.get("bandwidth_mbps")}
                    for i, l in enumerate(links)]
        return [{"wan_id": f"WAN-{i+1}", "isp": f"ISP-{i+1}"}
                for i in range(int(d.get("wan_count") or 1))]

    if kind == "area_ssid":
        areas = d.get("wireless_areas") or []
        ssids = d.get("ssids") or []
        out = []
        for area in areas:
            area_name = area if isinstance(area, str) else area.get("name")
            for ssid in ssids:
                out.append({
                    "area": area_name,
                    "ssid": ssid.get("name") if isinstance(ssid, dict) else ssid,
                    "auth": ssid.get("auth", "") if isinstance(ssid, dict) else "",
                    "gateway": ssid.get("gateway", "") if isinstance(ssid, dict) else "",
                    "vlan": ssid.get("vlan", "") if isinstance(ssid, dict) else "",
                })
        return out or [{"area": "默认区域", "ssid": "DEFAULT"}]

    if kind == "area":
        areas = d.get("wireless_areas") or []
        return [{"area": a if isinstance(a, str) else a.get("name")} for a in areas] \
            or [{"area": "默认区域"}]

    if kind == "roam_path":
        paths = d.get("roaming_paths") or []
        if paths:
            return [{"path": p.get("name") or f"{p.get('source')}->{p.get('destination')}",
                     "source": p.get("source"), "destination": p.get("destination")}
                    for p in paths]
        areas = [a if isinstance(a, str) else a.get("name") for a in (d.get("wireless_areas") or [])]
        if len(areas) >= 2:
            return [{"path": f"{a}->{b}", "source": a, "destination": b}
                    for a, b in zip(areas, areas[1:])]
        return [{"path": "默认漫游路径"}]

    if kind == "floor":
        return expand_params("area", profile)

    if kind == "tunnel_peer":
        tunnels = d.get("tunnels") or d.get("tunnel_peers") or []
        if tunnels:
            return [{"peer": t.get("peer") or t.get("name") or f"TUN-{i+1}",
                     "name": t.get("name", ""), "type": t.get("type", "IPSec"),
                     "expected": t.get("expected_state", "UP")}
                    for i, t in enumerate(tunnels)]
        return [{"peer": "*", "name": "ALL-TUNNELS", "type": "IPSec", "expected": "UP"}]

    if kind == "spoke_pair":
        pairs = d.get("spoke_pairs") or []
        if pairs:
            return [{"pair": p.get("name") or f"{p.get('source')}->{p.get('destination')}",
                     "source": p.get("source"), "destination": p.get("destination")}
                    for p in pairs]
        spokes = d.get("spoke_sites") or []
        if len(spokes) >= 2:
            return [{"pair": f"{a}->{b}", "source": a, "destination": b}
                    for i, a in enumerate(spokes) for b in spokes[i+1:]]
        return [{"pair": "SPOKE-PAIR"}]

    if kind == "dns_server":
        servers = d.get("dns_servers") or []
        return [{"dns_server": s} for s in servers] or [{"dns_server": "default"}]

    if kind == "flow":
        flows = d.get("business_flows") or []
        return [dict(f) for f in flows] or [{"flow_id": "DEFAULT-FLOW"}]

    if kind == "app":
        apps = d.get("critical_applications") or []
        return [{"app": a.get("name") if isinstance(a, dict) else a,
                 "url": a.get("url", "") if isinstance(a, dict) else ""} for a in apps] \
            or [{"app": "关键业务"}]

    if kind == "policy":
        pols = d.get("egress_policies") or []
        if pols:
            return [{"policy_id": p.get("id") or p.get("name"),
                     "source": p.get("source", ""), "destination": p.get("destination", ""),
                     "policy": p.get("policy", "allow")} for p in pols]
        return [{"policy_id": "SPECIAL-EGRESS"}]

    if kind == "port":
        ports = d.get("dot1x_ports") or []
        return [{"port": p.get("port") or p.get("name"),
                 "auth": p.get("auth", "802.1X")} for p in ports] or [{"port": "DOT1X-DEFAULT"}]

    if kind == "guest_ssid":
        ssids = d.get("ssids") or []
        guests = [s for s in ssids if isinstance(s, dict)
                  and (str(s.get("auth", "")).lower() in ("portal", "guest") or s.get("guest"))]
        if not guests:
            guests = [s for s in ssids if isinstance(s, dict) and "guest" in str(s.get("name", "")).lower()]
        if guests:
            return [{"ssid": s.get("name"), "vlan": s.get("vlan", ""),
                     "gateway": s.get("gateway", "")} for s in guests]
        return [{"ssid": "GUEST"}]

    if kind == "rate_policy":
        pols = d.get("rate_policies") or []
        if pols:
            return [{"policy_id": p.get("id") or p.get("name"),
                     "target": p.get("target", ""),
                     "rate_mbps": p.get("rate_mbps")} for p in pols]
        return [{"policy_id": "RATE-DEFAULT"}]

    raise ValueError(f"未知展开类型: {kind}")


@dataclass
class Plan:
    site: SiteProfile
    instances: list[CheckInstance] = field(default_factory=list)
    rule_trace: list[dict[str, Any]] = field(default_factory=list)

    def by_check(self, check_id: str) -> list[CheckInstance]:
        return [i for i in self.instances if i.check_id == check_id]

    def na_instances(self) -> list[CheckInstance]:
        return [i for i in self.instances if i.status == CheckStatus.NA]

    def coverage_check_ids(self) -> set[str]:
        return {i.check_id for i in self.instances}

    def summary(self) -> dict[str, int]:
        by_mode: dict[str, int] = {}
        for i in self.instances:
            by_mode[i.mode] = by_mode.get(i.mode, 0) + 1
        return {"instances": len(self.instances), **by_mode,
                "na": len(self.na_instances()),
                "covered_checks": len(self.coverage_check_ids())}


def build_plan(profile: SiteProfile, rules: list[dict[str, Any]] | None = None) -> Plan:
    """根据画像与规则生成验收计划。"""
    checks = load_checks()
    rules = rules if rules is not None else load_rules()
    ctx = profile.context()
    plan = Plan(site=profile)

    for rule in rules:
        rid = rule["id"]
        try:
            gate = evaluate(rule["when"], ctx)
        except ExpressionError as exc:
            raise ValueError(f"规则 {rid} 表达式求值失败: {exc}") from exc

        trace = {"rule_id": rid, "matched": gate, "generated": 0, "na": 0}
        for entry in rule.get("checks", []):
            cid = entry["id"]
            check = checks[cid]
            expand = entry.get("expand", "single")
            sub_when = entry.get("when")

            if not gate:
                inst = _make_na(check, rid, rule.get("na_reason", "规则条件不满足"), {})
                plan.instances.append(inst)
                trace["na"] += 1
                continue

            if sub_when:
                try:
                    sub_ok = evaluate(sub_when, ctx)
                except ExpressionError:
                    sub_ok = False
                if not sub_ok:
                    reason = entry.get("na_reason") or f"子条件不满足：{sub_when}"
                    plan.instances.append(_make_na(check, rid, reason, {}))
                    trace["na"] += 1
                    continue

            for params in expand_params(expand, profile):
                inst = CheckInstance(
                    instance_id=_instance_id(cid, params),
                    check_id=cid,
                    title=check.title,
                    category_l1=check.category_l1,
                    category_l2=check.category_l2,
                    layer=check.layer,
                    mode=check.mode,
                    priority=check.priority,
                    params=params,
                    rule_id=rid,
                    expected=check.expected,
                )
                plan.instances.append(inst)
                trace["generated"] += 1
        plan.rule_trace.append(trace)

    _assert_full_coverage(plan, checks)
    return plan


def _make_na(check, rule_id: str, reason: str, params: dict[str, Any]) -> CheckInstance:
    return CheckInstance(
        instance_id=check.id,
        check_id=check.id,
        title=check.title,
        category_l1=check.category_l1,
        category_l2=check.category_l2,
        layer=check.layer,
        mode=check.mode,
        priority=check.priority,
        params=params,
        status=CheckStatus.NA,
        rule_id=rule_id,
        na_reason=reason,
        expected=check.expected,
        conclusion_note=reason,
    )


def _instance_id(cid: str, params: dict[str, Any]) -> str:
    if not params:
        return cid
    return f"{cid}@{_identity(params)}"


def _assert_full_coverage(plan: Plan, checks: dict[str, Any]) -> None:
    missing = set(checks) - plan.coverage_check_ids()
    if missing:  # 规则配置缺口属于开发期错误，直接暴露
        raise RuntimeError(f"以下检查项未被任何规则覆盖: {sorted(missing)}")
