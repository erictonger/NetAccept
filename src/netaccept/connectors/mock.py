"""确定性 Mock 连接器。

在没有真实设备 / 平台的环境下，依据站点画像生成一份「自洽」的站点事实，
使「清单 → 采集 → 判定 → 证据 → 报告」全链路可离线演示与测试。

通过画像中的 ``simulate.faults`` 注入故障，例如::

    simulate:
      faults:
        - weak_ap: AP-23@F2      # 某 AP 信号弱 -> WLAN-002 WARNING
        - tunnel_down: SDW-TUN-02
        - high_cpu: EFW-01
        - ha_down: EFW
        - critical_alarm
        - dns_fail

真实连接器不会读取 ``simulate`` 段。
"""
from __future__ import annotations

from typing import Any

from ..models import SiteProfile
from .base import Connector


class MockConnector(Connector):
    name = "mock"

    def __init__(self, profile: SiteProfile, faults: list | None = None) -> None:
        super().__init__(profile)
        raw_faults = faults if faults is not None else (profile.get("simulate", {}) or {}).get("faults", [])
        self.faults = [self._normalize(f) for f in (raw_faults or [])]
        self._fault_set = set(self.faults)

    @staticmethod
    def _normalize(fault: Any) -> str:
        # 兼容 YAML 中写成 "- weak_ap: AP-23" 而被解析成 dict 的情况
        if isinstance(fault, dict):
            key, value = next(iter(fault.items()))
            return f"{key}:{value}" if value is not None else str(key)
        return str(fault)

    def _has(self, key: str) -> bool:
        return any(f == key or f.startswith(key + ":") or f.startswith(key + "=")
                   for f in self._fault_set)

    def _arg(self, key: str, default: str = "") -> str:
        for f in self._fault_set:
            if f.startswith(key + ":"):
                return f.split(":", 1)[1]
        return default

    # ------------------------------------------------------------------ facts
    def facts(self) -> dict[str, Any]:
        d = self.profile.data
        facts: dict[str, Any] = {
            "devices": self._devices(),
            "ha": self._ha(),
            "routes": self._routes(),
            "bgp": self._bgp(),
            "tunnels": self._tunnels(),
            "sdwan_rules": self._sdwan_rules(),
            "policy": self._policy(),
            "logging": self._logging(),
            "observability": self._observability(),
            "baseline": self._baseline(),
            "dns": self._dns(),
            "alarms": self._alarms(),
            "aps": self._aps(),
            "wan": self._wan(),
            "business_flows": self._business_flows(),
        }
        return facts

    # ------------------------------------------------------------ generators
    def _devices(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        high_cpu_target = self._arg("high_cpu")
        for inv in d_inv(self.profile):
            role = inv.get("role", "DEV")
            count = int(inv.get("count", 1))
            for i in range(1, count + 1):
                dev_id = inv.get("name") or f"{role}-{i:02d}"
                if count > 1 and inv.get("name") and not inv["name"].endswith(str(i)):
                    dev_id = f"{inv['name']}-{i}"
                cpu = 62 if dev_id == high_cpu_target else 28 + (i * 7) % 25
                mem = 48 + (i * 11) % 22
                out.append({
                    "id": dev_id,
                    "role": role,
                    "ip": inv.get("ip", f"10.0.{hash(role) % 200}.{i}"),
                    "online": True,
                    "cpu_pct": cpu,
                    "mem_pct": mem,
                    "temp_c": 38 + (i % 8),
                    "hw_alarm": dev_id == self._arg("hw_alarm"),
                    "version": "vR8.2.1" if role in ("EFW", "CSW") else "vS5.3.0",
                    "mgmt_ok": True,
                    "ntp_synced": True,
                    "syslog_enabled": True,
                })
        return out

    def _ha(self) -> dict[str, Any]:
        ha: dict[str, Any] = {}
        d = self.profile.data
        if d.get("has_firewall"):
            down = self._arg("ha_down") == "EFW" or self._has("ha_down:EFW")
            ha["EFW"] = {
                "present": True, "redundancy": "active-standby",
                "healthy": not down, "peer_up": not down,
                "config_sync": not down, "session_sync": not down,
                "mode": d.get("firewall_ha", False) and "HA" or "single",
            }
        for role, key in (("CSW", "csw_redundancy"), ("DSW", "dsw_redundancy"),
                          ("INTSW", "intsw_redundancy")):
            mode = d.get(key, "none")
            if mode and mode != "none":
                down = self._arg("ha_down") == role
                ha[role] = {
                    "present": True, "redundancy": mode,
                    "healthy": not down, "peerlink_up": not down,
                    "mad_ok": not down, "members": 2,
                }
        return ha

    def _routes(self) -> list[dict[str, Any]]:
        routes = [
            {"role": "EFW", "prefix": "0.0.0.0/0", "nexthop": "10.0.0.254", "proto": "static", "present": True},
            {"role": "CSW", "prefix": "10.10.0.0/16", "nexthop": "10.0.0.1", "proto": "static", "present": True},
            {"role": "CSW", "prefix": "10.20.0.0/16", "nexthop": "10.0.0.1", "proto": "static", "present": True},
        ]
        for cidr in self.profile.get("lan_cidrs") or []:
            routes.append({"role": "CSW", "prefix": cidr, "nexthop": "Vlanif",
                           "proto": "connected", "present": True})
        if self._has("missing_route"):
            routes[1]["present"] = False
        return routes

    def _bgp(self) -> list[dict[str, Any]]:
        if not self.profile.get("has_firewall"):
            return []
        return [
            {"role": "EFW", "neighbor": "203.0.113.10", "state": "Established", "asn": 65001},
            {"role": "EFW", "neighbor": "203.0.113.11", "state": "Established", "asn": 65001},
        ]

    def _tunnels(self) -> list[dict[str, Any]]:
        down = self._arg("tunnel_down")
        out = []
        for t in self.profile.get("tunnels") or []:
            name = t.get("name") or t.get("peer")
            state = "DOWN" if name == down or t.get("peer") == down else "UP"
            out.append({"name": name, "peer": t.get("peer"),
                        "type": t.get("type", "IPSec"), "state": state})
        return out

    def _sdwan_rules(self) -> list[dict[str, Any]]:
        if not self.profile.get("has_sdwan"):
            return []
        return [
            {"rule": "RULE-CROSS-BORDER", "members": ["ISP-1", "ISP-IEPL"],
             "sla": {"latency_ms": 120, "loss_pct": 0.1}, "active": True, "match": True},
            {"rule": "RULE-GUEST-DIRECT", "members": ["ISP-2"],
             "sla": {"latency_ms": 30, "loss_pct": 0.0}, "active": True, "match": True},
        ]

    def _policy(self) -> list[dict[str, Any]]:
        out = []
        for i, p in enumerate(self.profile.get("egress_policies") or []):
            out.append({"id": p.get("id", f"POL-{i+1}"), "configured": True,
                       "hit_count": 1280 + i * 37, "nat_ok": True})
        if self.profile.get("has_firewall"):
            out.append({"id": "POL-DEFAULT-DENY", "configured": True,
                        "hit_count": 0, "nat_ok": True})
        return out

    def _logging(self) -> dict[str, Any]:
        return {"syslog_ok": True, "last_log_min": 1, "buffer_drops": 0}

    def _observability(self) -> dict[str, Any]:
        return {"ntp_synced": True, "syslog_reporting": True, "snmp_reporting": True,
                "netflow_reporting": True, "last_report_min": 2,
                "ntp_server": "ntp.example.internal"}

    def _baseline(self) -> dict[str, Any]:
        drift = [] if not self._has("baseline_drift") else ["ntp-server mismatch on EFW-01"]
        return {"version_ok": not self._has("version_mismatch"),
                "golden_config_match": not drift, "drift": drift}

    def _dns(self) -> dict[str, Any]:
        servers = self.profile.get("dns_servers") or []
        domains = self.profile.get("domain_list") or ["example.com"]
        fail = self._has("dns_fail")
        resolutions = []
        for srv in servers:
            for dom in domains[:2]:
                resolutions.append({
                    "server": srv, "domain": dom,
                    "ok": not fail, "ip": "198.51.100.7" if not fail else None,
                    "rtt_ms": 12 + (hash(dom) % 20),
                })
        ping = [{"ip": "198.51.100.7", "ok": not fail, "rtt_ms": 18}]
        geo = [{"ip": "198.51.100.7", "expected_region": self.profile.get("region", "CN"),
                "actual_region": self.profile.get("region", "CN"), "ok": not fail}]
        return {"tool_ok": True, "config_match": True, "evidence_saved": True,
                "servers": servers, "resolutions": resolutions, "ping": ping, "geo": geo}

    def _alarms(self) -> list[dict[str, Any]]:
        alarms: list[dict[str, Any]] = []
        if self._has("critical_alarm"):
            alarms.append({"level": "critical", "text": "EFW-01 HA heartbeat lost", "minutes": 3})
        return alarms

    def _aps(self) -> list[dict[str, Any]]:
        aps: list[dict[str, Any]] = []
        idx = 1
        weak_target = self._arg("weak_ap")
        for area in self.profile.get("wireless_areas") or []:
            area_name = area if isinstance(area, str) else area.get("name")
            for _ in range(6):
                ap_id = f"AP-{idx:02d}"
                rssi = -48 - (idx % 12)
                if weak_target and (weak_target.startswith(ap_id) or weak_target.split("@")[0] == ap_id):
                    rssi = -72
                aps.append({"id": ap_id, "area": area_name, "rssi": rssi,
                             "channel": 36 + (idx % 8) * 4, "status": "online"})
                idx += 1
        # 确保注入的弱信号 AP 一定存在
        if weak_target:
            ap_id = weak_target.split("@")[0]
            area = weak_target.split("@")[1] if "@" in weak_target else (self.profile.get("wireless_areas") or ["默认"])[0]
            existing = next((a for a in aps if a["id"] == ap_id), None)
            if existing is None:
                aps.append({"id": ap_id, "area": area, "rssi": -72, "channel": 149, "status": "online"})
            else:
                existing["rssi"] = -72
                existing["area"] = area  # 以故障声明的区域为准
        return aps

    def _wan(self) -> list[dict[str, Any]]:
        out = []
        for i, link in enumerate(self.profile.get("wan_links") or []):
            down = self._arg("wan_down")
            is_down = bool(down and (down == link.get("id") or down == f"WAN{i+1}"))
            out.append({"id": link.get("id", f"WAN{i+1}"), "isp": link.get("isp"),
                        "up": not is_down, "latency_ms": 8 + i * 3,
                        "bw_mbps": link.get("bandwidth_mbps", 500),
                        "measured_mbps": int(link.get("bandwidth_mbps", 500) * 0.92)})
        return out

    def _business_flows(self) -> list[dict[str, Any]]:
        out = []
        for bf in self.profile.get("business_flows") or []:
            degraded = self._has("flow_degrade")
            exp = bf.get("expected_result", {}) or {}
            out.append({
                "flow_id": bf.get("flow_id"),
                "success_rate": 0.999 if not degraded else 0.97,
                "rtt_ms": min(exp.get("rtt_ms_lte", 200) - 10, 60) if not degraded else exp.get("rtt_ms_lte", 200) + 40,
                "path": bf.get("expected_path", []),
                "policy": bf.get("expected_policy", "allow"),
                "ok": not degraded,
            })
        return out


def d_inv(profile: SiteProfile) -> list[dict[str, Any]]:
    return profile.get("device_inventory") or []
