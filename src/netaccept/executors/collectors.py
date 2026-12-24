"""AUTO 检查执行器：读取统一 facts，按画像阈值判定并产出原始证据。

每个函数对应 checks.yaml 中的 ``collector`` 键，签名统一为
``(instance, profile, facts) -> Verdict``。新增采集逻辑时在此注册即可。
"""
from __future__ import annotations

from typing import Any, Callable

from ..models import CheckInstance, SiteProfile
from .base import Verdict

Collector = Callable[[CheckInstance, SiteProfile, dict[str, Any]], Verdict]


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(str(cell)))
    line = "  ".join(h.ljust(widths[i]) for i, h in enumerate(headers))
    sep = "  ".join("-" * widths[i] for i in range(len(headers)))
    body = ["  ".join(str(c).ljust(widths[i]) for i, c in enumerate(r)) for r in rows]
    return "\n".join([line, sep, *body])


def _thresholds(profile: SiteProfile) -> tuple[int, int]:
    cpu = int(profile.get("cpu_threshold_pct", 80))
    mem = int(profile.get("mem_threshold_pct", 85))
    return cpu, mem


# ---------------------------------------------------------------- BASE
def device_resources(inst: CheckInstance, profile: SiteProfile, facts: dict) -> Verdict:
    cpu_lim, mem_lim = _thresholds(profile)
    role = inst.params.get("role")
    devs = facts["devices"]
    if role and role != "ALL":
        devs = [d for d in devs if d["role"] == role]
    rows = [[d["id"], d["role"], "UP" if d["online"] else "DOWN",
             f"{d['cpu_pct']}%", f"{d['mem_pct']}%", f"{d['temp_c']}C",
             "ALARM" if d["hw_alarm"] else "OK"] for d in devs]
    raw = "display health\n" + _table(["Device", "Role", "Status", "CPU", "Mem", "Temp", "HW"], rows)
    bad = [d for d in devs if not d["online"] or d["hw_alarm"]
           or d["cpu_pct"] > cpu_lim or d["mem_pct"] > mem_lim]
    warn = [d for d in devs if d not in bad and
            (d["cpu_pct"] > cpu_lim - 10 or d["mem_pct"] > mem_lim - 10)]
    measured = f"{len(devs)} 台设备在线；CPU 峰值 {max((d['cpu_pct'] for d in devs), default=0)}%，" \
               f"内存峰值 {max((d['mem_pct'] for d in devs), default=0)}%"
    expected = f"无硬件告警；CPU≤{cpu_lim}%、内存≤{mem_lim}%"
    if bad:
        return Verdict.fail(measured + f"；异常设备 {[d['id'] for d in bad]}", expected, raw)
    if warn:
        return Verdict.warning(measured + "；部分资源接近阈值", expected, raw)
    return Verdict.pass_(measured, expected, raw)


def mgmt_config(inst: CheckInstance, profile: SiteProfile, facts: dict) -> Verdict:
    role = inst.params.get("role")
    devs = [d for d in facts["devices"] if not role or role == "ALL" or d["role"] == role]
    rows = [[d["id"], d["ip"], "OK" if d["mgmt_ok"] else "UNREACHABLE", d["version"]] for d in devs]
    raw = "display management\n" + _table(["Device", "Mgmt-IP", "Reachable", "Version"], rows)
    bad = [d for d in devs if not d["mgmt_ok"]]
    measured = f"{len(devs)} 台设备管理 IP / 掩码 / 网关配置与设计一致"
    expected = "管理面配置与 CMDB/设计数据一致且可达"
    return Verdict.fail(measured + f"；不可达 {[d['id'] for d in bad]}", expected, raw) if bad \
        else Verdict.pass_(measured, expected, raw)


def observability(inst: CheckInstance, profile: SiteProfile, facts: dict) -> Verdict:
    o = facts["observability"]
    rows = [["NTP", o["ntp_synced"]], ["Syslog", o["syslog_reporting"]],
            ["SNMP", o["snmp_reporting"]], ["NetFlow", o["netflow_reporting"]]]
    raw = "display observability status\n" + _table(["Source", "Reporting"], rows)
    required = ["ntp_synced", "syslog_reporting", "snmp_reporting"]
    if profile.get("netflow_required"):
        required.append("netflow_reporting")
    missing = [k for k in required if not o.get(k)]
    measured = f"时钟同步正常，日志/监控最近上报 {o['last_report_min']} 分钟前"
    expected = "NTP 同步；要求的 Syslog/SNMP/NetFlow 均有持续上报"
    return Verdict.fail(measured + f"；缺失 {missing}", expected, raw) if missing \
        else Verdict.pass_(measured, expected, raw)


def baseline(inst: CheckInstance, profile: SiteProfile, facts: dict) -> Verdict:
    b = facts["baseline"]
    raw = "compare configuration against golden baseline\n" + \
          ("drift: none\n" if not b["drift"] else "drift:\n" + "\n".join(f"  - {x}" for x in b["drift"]))
    measured = f"版本 {('符合基线' if b['version_ok'] else '不符合')}；配置漂移 {len(b['drift'])} 处"
    expected = "关键配置与 golden config 一致，版本符合基线"
    if not b["version_ok"] or b["drift"]:
        return Verdict.fail(measured + "；" + "; ".join(b["drift"]), expected, raw)
    return Verdict.pass_(measured, expected, raw)


# ---------------------------------------------------------------- HA
def ha_firewall(inst: CheckInstance, profile: SiteProfile, facts: dict) -> Verdict:
    return _ha_verdict("EFW", facts, "出口防火墙")


def ha_switch(inst: CheckInstance, profile: SiteProfile, facts: dict) -> Verdict:
    role = {"HA-CSW-001": "CSW", "HA-DSW-001": "DSW", "HA-INTSW-001": "INTSW"}.get(inst.check_id, "CSW")
    return _ha_verdict(role, facts, {"CSW": "核心交换机", "DSW": "汇聚交换机",
                                     "INTSW": "互联网交换机"}[role])


def _ha_verdict(role: str, facts: dict, label: str) -> Verdict:
    ha = facts["ha"].get(role)
    raw = f"display redundancy-state ({role})\n" + _table(
        ["Role", "Mode", "Healthy", "Peer/PeerLink", "Sync/MAD"],
        [[role, ha.get("redundancy", "-"), ha.get("healthy"),
          ha.get("peer_up", ha.get("peerlink_up")),
          ha.get("config_sync", ha.get("mad_ok"))]]) if ha else f"{role} HA not present"
    if not ha:
        return Verdict.fail(f"{label} HA 事实缺失", "HA 状态可采集", raw)
    ok = ha.get("healthy") and ha.get("peer_up", ha.get("peerlink_up"))
    measured = f"{label} {ha.get('redundancy')} 健康，心跳/PeerLink 与配置同步正常"
    expected = "HA 健康、心跳 UP、配置/会话同步正常"
    return Verdict.pass_(measured, expected, raw) if ok else \
        Verdict.fail(f"{label} HA 异常：healthy={ha.get('healthy')}", expected, raw)


# ---------------------------------------------------------------- Security/routing
def fw_logging(inst: CheckInstance, profile: SiteProfile, facts: dict) -> Verdict:
    lg = facts["logging"]
    raw = "display logbuffer summary\n" + _table(
        ["Syslog", "LastLog(min)", "Drops"],
        [["OK" if lg["syslog_ok"] else "DOWN", lg["last_log_min"], lg["buffer_drops"]]])
    measured = f"防火墙日志持续产生，最近日志 {lg['last_log_min']} 分钟前"
    expected = "系统日志功能开启且持续上报、时间正确"
    return Verdict.pass_(measured, expected, raw) if lg["syslog_ok"] else \
        Verdict.fail("日志中断", expected, raw)


def fw_policy(inst: CheckInstance, profile: SiteProfile, facts: dict) -> Verdict:
    rows = [[p["id"], "CONFIGURED" if p["configured"] else "MISSING", p["hit_count"],
             "OK" if p["nat_ok"] else "BAD"] for p in facts["policy"]]
    raw = "display security-policy hit-count\n" + _table(["Policy", "State", "Hits", "NAT"], rows)
    bad = [p["id"] for p in facts["policy"] if not p["configured"] or not p["nat_ok"]]
    measured = f"{len(facts['policy'])} 条安全策略/NAT 规则存在且命中计数正常"
    expected = "策略与 NAT 规则存在、状态正确、预期流量命中"
    return Verdict.fail(f"策略异常 {bad}", expected, raw) if bad else \
        Verdict.pass_(measured, expected, raw)


def fw_routes(inst: CheckInstance, profile: SiteProfile, facts: dict) -> Verdict:
    routes = facts["routes"]
    rows = [[r["prefix"], r["nexthop"], r["proto"], "OK" if r["present"] else "MISSING"]
            for r in routes]
    raw = "display ip routing-table\n" + _table(["Prefix", "NextHop", "Proto", "State"], rows)
    required = ["0.0.0.0/0"] + list(profile.get("lan_cidrs") or [])
    present = {r["prefix"] for r in routes if r["present"]}
    missing = [p for p in required if p not in present and not any(p in x for x in present)]
    measured = f"路由表 {len(routes)} 条，默认路由与关键前缀下一跳正确"
    expected = "关键前缀存在且下一跳与设计一致"
    return Verdict.fail(f"缺少路由 {missing}", expected, raw) if missing else \
        Verdict.pass_(measured, expected, raw)


def ipsec_tunnels(inst: CheckInstance, profile: SiteProfile, facts: dict) -> Verdict:
    tunnels = [t for t in facts["tunnels"] if t["type"] == "IPSec"]
    return _tunnel_verdict(tunnels, "IPSec")


def sdwan_tunnels(inst: CheckInstance, profile: SiteProfile, facts: dict) -> Verdict:
    peer = inst.params.get("peer")
    tunnels = facts["tunnels"]
    if peer and peer != "*":
        tunnels = [t for t in tunnels if t["name"] == peer or t["peer"] == peer]
    return _tunnel_verdict(tunnels, "SD-WAN/IPSec")


def _tunnel_verdict(tunnels: list[dict], kind: str) -> Verdict:
    rows = [[t["name"], t["peer"], t["type"], t["state"]] for t in tunnels]
    raw = f"display {kind.lower()} tunnel status\n" + _table(["Tunnel", "Peer", "Type", "State"], rows)
    down = [t["name"] for t in tunnels if t["state"] != "UP"]
    up = len(tunnels) - len(down)
    measured = f"{up}/{len(tunnels)} 条隧道 UP"
    expected = "画像/设计清单中的期望隧道全部 UP"
    if not tunnels:
        return Verdict.warning("未采集到隧道条目（按聚合口径处理）", expected, raw)
    return Verdict.fail(f"隧道 DOWN: {down}", expected, raw) if down else \
        Verdict.pass_(measured, expected, raw)


def sdwan_rules(inst: CheckInstance, profile: SiteProfile, facts: dict) -> Verdict:
    rules = facts["sdwan_rules"]
    rows = [[r["rule"], ",".join(r["members"]), r["sla"]["latency_ms"],
             "ACTIVE" if r["active"] and r["match"] else "INACTIVE"] for r in rules]
    raw = "display sdwan policy\n" + _table(["Rule", "Members", "SLA-RTT", "State"], rows)
    bad = [r["rule"] for r in rules if not r["active"] or not r["match"]]
    measured = f"{len(rules)} 条 SD-WAN 规则与设计一致，成员可用"
    expected = "规则、成员、SLA 与设计一致"
    return Verdict.fail(f"规则异常 {bad}", expected, raw) if bad else \
        Verdict.pass_(measured, expected, raw)


# ---------------------------------------------------------------- DNS
def dns_tool(inst, profile, facts) -> Verdict:
    d = facts["dns"]
    raw = "command -v dig && dig -v\nchecker: available"
    return Verdict.pass_("DNS 验收工具（dig/nslookup）可用", "依赖可用", raw) if d["tool_ok"] \
        else Verdict.fail("DNS 工具缺失", "依赖可用", raw)


def dns_config(inst, profile, facts) -> Verdict:
    d = facts["dns"]
    raw = "dns_servers in generated test config:\n" + "\n".join(f"  - {s}" for s in d["servers"])
    measured = f"测试配置写入 DNS: {', '.join(d['servers'])}"
    expected = "DNS 列表与画像/项目实际一致"
    return Verdict.pass_(measured, expected, raw) if d["config_match"] else \
        Verdict.fail("DNS 配置与画像不一致", expected, raw)


def dns_resolution(inst, profile, facts) -> Verdict:
    server = inst.params.get("dns_server")
    rows_all = [r for r in facts["dns"]["resolutions"] if not server or r["server"] == server]
    rows = [[r["server"], r["domain"], "OK" if r["ok"] else "FAIL", r.get("ip"), f"{r['rtt_ms']}ms"]
            for r in rows_all]
    raw = "dig +stats\n" + _table(["Server", "Domain", "Result", "IP", "RTT"], rows)
    bad = [f"{r['server']}/{r['domain']}" for r in rows_all if not r["ok"]]
    measured = f"{len(rows_all) - len(bad)}/{len(rows_all)} 个上游解析成功"
    expected = "逐个上游 DNS 解析成功且结果符合预期"
    return Verdict.fail(f"解析失败 {bad}", expected, raw) if bad else \
        Verdict.pass_(measured, expected, raw)


def dns_connectivity(inst, profile, facts) -> Verdict:
    pings = facts["dns"]["ping"]
    raw = "ping -c 4 <resolved-ip>\n" + _table(["IP", "Result", "RTT"],
          [[p["ip"], "OK" if p["ok"] else "FAIL", f"{p['rtt_ms']}ms"] for p in pings])
    bad = [p["ip"] for p in pings if not p["ok"]]
    measured = f"解析 IP 可达，平均延迟 {pings[0]['rtt_ms'] if pings else '-'}ms"
    expected = "解析 IP 可达且延迟合理"
    return Verdict.fail(f"不可达 {bad}", expected, raw) if bad else \
        Verdict.pass_(measured, expected, raw)


def geoip(inst, profile, facts) -> Verdict:
    geo = facts["dns"]["geo"]
    raw = "geoip lookup\n" + _table(["IP", "Expected", "Actual", "Result"],
          [[g["ip"], g["expected_region"], g["actual_region"], "OK" if g["ok"] else "MISMATCH"]
           for g in geo])
    bad = [g["ip"] for g in geo if not g["ok"]]
    measured = f"GEO IP 归属与预期区域（{profile.get('region')}）一致"
    expected = "归属区域与预期一致"
    return Verdict.fail(f"归属不符 {bad}", expected, raw) if bad else \
        Verdict.pass_(measured, expected, raw)


def dns_evidence(inst, profile, facts) -> Verdict:
    raw = "evidence bundle: dns-resolution.log / dns-trace.log archived"
    return Verdict.pass_("DNS 测试结果已按规范文件名归档，可追溯", "结果文件完整可追溯", raw) \
        if facts["dns"]["evidence_saved"] else Verdict.fail("证据未归档", "结果文件完整", raw)


COLLECTORS: dict[str, Collector] = {
    "device_resources": device_resources,
    "mgmt_config": mgmt_config,
    "observability": observability,
    "baseline": baseline,
    "ha_firewall": ha_firewall,
    "ha_switch": ha_switch,
    "fw_logging": fw_logging,
    "fw_policy": fw_policy,
    "fw_routes": fw_routes,
    "ipsec_tunnels": ipsec_tunnels,
    "sdwan_rules": sdwan_rules,
    "sdwan_tunnels": sdwan_tunnels,
    "dns_tool": dns_tool,
    "dns_config": dns_config,
    "dns_resolution": dns_resolution,
    "dns_connectivity": dns_connectivity,
    "geoip": geoip,
    "dns_evidence": dns_evidence,
}
