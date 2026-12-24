"""SEMI / MANUAL 项的离线模拟执行。

真实流程中这些项由工具采集数据、人工确认或现场上传证据；
本模块仅在 ``--simulate-human`` 演示 / 测试模式下，依据 facts 生成一份
**带证据文本的模拟结果**，以便端到端验证报告与统计逻辑。
"""
from __future__ import annotations

from typing import Any

from ..models import CheckInstance, SiteProfile
from .base import Verdict


def simulate(inst: CheckInstance, profile: SiteProfile, facts: dict[str, Any]) -> Verdict:
    cid = inst.check_id
    handler = _DISPATCH.get(cid, _generic)
    return handler(inst, profile, facts)


def _generic(inst: CheckInstance, profile: SiteProfile, facts: dict) -> Verdict:
    raw = (f"[SIMULATED {inst.mode}] {inst.title}\n"
           f"对象: {inst.params or '默认'}\n结果: 人工按标准流程完成并上传证据。")
    return Verdict.pass_(f"{inst.title} 已按标准完成（模拟）", inst.expected or "符合验收标准", raw,
                         simulated=True)


# ---------------------------------------------------------------- wireless
def _wlan001(inst, profile, facts):
    p = inst.params
    raw = ("SSID 入网探测\n"
           f"  area={p.get('area')} ssid={p.get('ssid')} auth={p.get('auth')}\n"
           "  discover -> associate -> DHCP -> gateway ping: OK\n"
           "  dhcp=10.10.x.x  gateway_reply=3ms")
    return Verdict.pass_(
        f"{p.get('area')} / {p.get('ssid')} 关联认证、DHCP、网关访问均成功",
        "SSID 可发现、可认证、获取地址并访问网关", raw, simulated=True)


def _wlan002(inst, profile, facts):
    area = inst.params.get("area")
    threshold = int(profile.get("rssi_threshold_dbm", -65))
    aps = [a for a in facts["aps"] if a["area"] == area]
    weak = [a for a in aps if a["rssi"] < threshold]
    rows = "\n".join(f"  {a['id']} {a['rssi']} dBm ch{a['channel']}" for a in aps)
    raw = f"RSSI survey @ {area} (threshold {threshold} dBm)\n{rows}"
    measured = f"{area} 共 {len(aps)} 个 AP，最弱 {min((a['rssi'] for a in aps), default='-')} dBm"
    if weak:
        weak_ids = "、".join(a["id"] for a in weak)
        return Verdict.warning(
            measured + f"；{weak_ids} 低于阈值 {threshold} dBm",
            f"所有点位 RSSI ≥ {threshold} dBm", raw, weak_ap=[a["id"] for a in weak], simulated=True)
    return Verdict.pass_(measured, f"RSSI ≥ {threshold} dBm", raw, simulated=True)


def _wlan003(inst, profile, facts):
    p = inst.params
    raw = (f"roaming test path={p.get('path')}\n"
           "  reassociations=1  handoff_latency=48ms  packet_loss=0%")
    return Verdict.pass_(f"漫游路径 {p.get('path')} 切换正常，时延 48ms、无丢包",
                         "漫游切换成功，时延/丢包在允许区间", raw, simulated=True)


def _wlan004(inst, profile, facts):
    raw = f"[SIMULATED PHOTO] heatmap-{inst.params.get('area')}.pdf 已上传（模拟）"
    return Verdict.pass_(f"{inst.params.get('area')} 热力图报告已留存",
                         "提供覆盖热力图/报告", raw, evidence_kind="photo", simulated=True)


# ---------------------------------------------------------------- WAN / cutover
def _cutover003(inst, profile, facts):
    wan_id = inst.params.get("wan_id")
    link = next((w for w in facts["wan"] if w["id"] == wan_id), None)
    if not link:
        return _generic(inst, profile, facts)
    raw = (f"speedtest {link['isp']} {wan_id}\n"
           f"  bandwidth={link['bw_mbps']}Mbps measured={link['measured_mbps']}Mbps "
           f"rtt={link['latency_ms']}ms up={link['up']}")
    if not link["up"]:
        return Verdict.fail(f"{wan_id}({link['isp']}) 链路 DOWN", "线路 UP 且测速达标", raw, simulated=True)
    return Verdict.pass_(
        f"{wan_id} {link['isp']} UP，实测 {link['measured_mbps']}/{link['bw_mbps']} Mbps",
        "线路 UP 且测速符合设计", raw, simulated=True)


_BACKUP_TARGET = {
    "CUTOVER-004": "出口防火墙",
    "CUTOVER-005": "互联网交换机",
    "CUTOVER-006": "核心/汇聚交换机",
}


def _backup(inst, profile, facts):
    # 外发文案使用对象名而非内部检查编码；编码仅保留在原始证据文件名中（内部审计）
    target = (inst.params.get("role")
              or _BACKUP_TARGET.get(inst.check_id, inst.title))
    raw = f"backup running-config -> backup/{inst.check_id}-{target}.cfg (sha256:simulated)"
    return Verdict.pass_(f"{target} 配置已导出并可读取（模拟备份）",
                         "备份完成且可读取", raw, simulated=True)


def _physical(inst, profile, facts):
    kind = {"BASE-001": "链路与布线", "BASE-002": "电源与接地", "BASE-008": "机柜安装照片"}.get(inst.check_id, "现场项")
    cab = inst.params.get("cabinet", "默认机柜")
    raw = (f"[SIMULATED FIELD EVIDENCE] {kind} @ {cab}\n"
           "  checklist: labels=ok, cable_management=ok, grounding=ok, photos=3")
    return Verdict.pass_(f"{cab} {kind}现场核查通过，证据已上传（模拟）",
                         "现场工艺合格且照片/记录齐备", raw, evidence_kind="photo", simulated=True)


def _failover(inst, profile, facts):
    raw = ("failover test (action controlled by engineer, probe running)\n"
           "  trigger=active-standby switch  packet_loss_during_switch=2/200  "
           "convergence=1.8s  business_recovered=yes")
    return Verdict.pass_("主备/冗余切换成功，业务在允许丢包与时延内恢复",
                         "切换期间业务不中断或在允许窗口内恢复", raw, simulated=True)


def _multiwan(inst, profile, facts):
    raw = "multi-WAN failover: primary down -> backup up, convergence=2.1s, loss=3/300"
    return Verdict.pass_("主 WAN 故障后自动切换到备 WAN，业务收敛",
                        "双 WAN 冗余且故障自动收敛", raw, simulated=True)


# ---------------------------------------------------------------- SD-WAN / access
def _sdwan003(inst, profile, facts):
    rows = []
    for r in facts["sdwan_rules"]:
        s = r["sla"]
        rows.append(f"  {r['rule']}: rtt={s['latency_ms']}ms loss={s['loss_pct']}%")
    raw = "SLA path verification\n" + "\n".join(rows)
    return Verdict.pass_("SD-WAN 路径/SLA 选路与策略匹配", "路径与 SLA 符合设计", raw, simulated=True)


def _sdwan004(inst, profile, facts):
    p = inst.params
    raw = f"spoke interconnect {p.get('source')} -> {p.get('destination')}: reachable, rtt=42ms"
    return Verdict.pass_(f"Spoke 互访 {p.get('pair')} 可达", "Spoke 间互访符合策略", raw, simulated=True)


def _access(inst, profile, facts):
    raw = f"{inst.check_id} access-policy probe: OK (simulated)\n  params={inst.params}"
    return Verdict.pass_(f"{inst.title} 验证通过", "认证/隔离/策略命中符合设计", raw, simulated=True)


# ---------------------------------------------------------------- business
def _biz001(inst, profile, facts):
    raw = "curl -I https://www.example.com -> 200, rtt=24ms"
    return Verdict.pass_("公网访问正常", "互联网访问成功且延迟合理", raw, simulated=True)


def _biz003(inst, profile, facts):
    raw = "end-to-end regression: all critical flows passed (simulated)"
    return Verdict.pass_("端到端业务链路回归通过", "关键业务链路回归无异常", raw, simulated=True)


def _biz004(inst, profile, facts):
    fid = inst.params.get("flow_id")
    bf = next((f for f in facts["business_flows"] if f["flow_id"] == fid), None)
    exp = inst.params.get("expected_result", {}) or {}
    raw = (f"business-flow probe {fid}\n"
           f"  path={inst.params.get('expected_path')}\n"
           f"  success_rate={bf['success_rate'] if bf else '-'} "
           f"rtt={bf['rtt_ms'] if bf else '-'}ms policy={inst.params.get('expected_policy')}")
    if not bf:
        return Verdict.warning("无探测结果", "按画像阈值判定", raw, simulated=True)
    rate_ok = bf["success_rate"] >= float(exp.get("success_rate_gte", 0.99))
    rtt_ok = bf["rtt_ms"] <= float(exp.get("rtt_ms_lte", 500))
    measured = f"{fid}: 成功率 {bf['success_rate']:.3f}，RTT {bf['rtt_ms']}ms，路径/策略符合"
    expected = f"成功率≥{exp.get('success_rate_gte')}，RTT≤{exp.get('rtt_ms_lte')}ms，路径符合"
    if not (rate_ok and rtt_ok):
        return Verdict.fail(measured + "（超出阈值）", expected, raw, simulated=True)
    return Verdict.pass_(measured, expected, raw, simulated=True)


def _biz005(inst, profile, facts):
    p = inst.params
    limit = p.get("rate_mbps", 20)
    raw = f"iperf rate-limit test {p.get('policy_id')}: limited={limit}Mbps measured={limit*0.97:.1f}Mbps"
    return Verdict.pass_(f"限速策略 {p.get('policy_id')} 生效（约 {limit} Mbps）",
                         "实际速率符合限速配置", raw, simulated=True)


_DISPATCH = {
    "WLAN-001": _wlan001,
    "WLAN-002": _wlan002,
    "WLAN-003": _wlan003,
    "WLAN-004": _wlan004,
    "CUTOVER-003": _cutover003,
    "CUTOVER-004": _backup,
    "CUTOVER-005": _backup,
    "CUTOVER-006": _backup,
    "BASE-001": _physical,
    "BASE-002": _physical,
    "BASE-008": _physical,
    "HA-FW-002": _failover,
    "HA-CSW-002": _failover,
    "HA-DSW-002": _failover,
    "HA-INTSW-002": _failover,
    "HA-LINK-001": _failover,
    "SDWAN-001": _multiwan,
    "SDWAN-003": _sdwan003,
    "SDWAN-004": _sdwan004,
    "ACCESS-001": _access,
    "ACCESS-002": _access,
    "ACCESS-003": _access,
    "BIZ-001": _biz001,
    "BIZ-002": _generic,
    "BIZ-003": _biz003,
    "BIZ-004": _biz004,
    "BIZ-005": _biz005,
    "BIZ-006": _access,
    "CUTOVER-001": _generic,
    "CUTOVER-002": _generic,
}
