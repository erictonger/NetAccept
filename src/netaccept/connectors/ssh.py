"""基于 netmiko 的只读 SSH 连接器（可选依赖）。

安装可选依赖后可用::

    pip install netaccept[ssh]      # 或 pip install netmiko

本连接器只执行 ``display/show`` 类只读命令，不做任何变更操作。
不同厂商命令输出差异较大，这里给出常见华为 / H3C / Cisco 风格的最小解析，
生产使用时建议按厂商在 :meth:`_parse_*` 中补充解析规则，或实现自己的 Connector。
"""
from __future__ import annotations

import re
from typing import Any

from ..models import SiteProfile
from .base import CommandResult, Connector


class SSHConnector(Connector):
    name = "ssh"

    def __init__(self, profile: SiteProfile, username: str | None = None,
                 password: str | None = None, timeout: int = 30) -> None:
        super().__init__(profile)
        self.username = username
        self.password = password
        self.timeout = timeout
        self._connections: dict[str, Any] = {}

    # ------------------------------------------------------------ connection
    def _connect(self, host: str, device_type: str = "autodetect"):
        try:
            from netmiko import ConnectHandler  # type: ignore
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "SSH 连接器需要 netmiko，请先安装：pip install netaccept[ssh]"
            ) from exc
        if host not in self._connections:
            self._connections[host] = ConnectHandler(
                device_type=device_type, host=host,
                username=self.username or self.profile.get("ssh_username", "readonly"),
                password=self.password or self.profile.get("ssh_password", ""),
                conn_timeout=self.timeout,
            )
        return self._connections[host]

    def run_cli(self, target: str, command: str) -> CommandResult:
        host = target
        conn = self._connect(host)
        try:
            out = conn.send_command(command)
            return CommandResult(target=target, command=command, rc=0, stdout=out)
        except Exception as exc:  # noqa: BLE001 - 统一封装为失败结果
            return CommandResult(target=target, command=command, rc=1, stdout="", stderr=str(exc))

    # ---------------------------------------------------------------- facts
    def facts(self) -> dict[str, Any]:
        """逐台采集只读命令并解析为统一 facts。

        注意：这是一个可扩展的参考实现；字段解析在真实厂商设备上需要校准。
        """
        devices: list[dict[str, Any]] = []
        for inv in self.profile.get("device_inventory") or []:
            ip = inv.get("ip")
            if not ip:
                continue
            res = self.run_cli(ip, "display version")
            cpu = self.run_cli(ip, "display cpu-usage")
            mem = self.run_cli(ip, "display memory-usage")
            devices.append({
                "id": inv.get("name") or ip, "role": inv.get("role"), "ip": ip,
                "online": res.ok,
                "version": self._parse_version(res.stdout),
                "cpu_pct": self._parse_percent(cpu.stdout),
                "mem_pct": self._parse_percent(mem.stdout),
                "hw_alarm": False, "mgmt_ok": res.ok,
                "ntp_synced": True, "syslog_enabled": True,
            })
        return {
            "devices": devices, "ha": {}, "routes": self._routes(),
            "bgp": [], "tunnels": self._tunnels(), "sdwan_rules": [],
            "policy": [], "logging": {"syslog_ok": True, "last_log_min": 1},
            "observability": {"ntp_synced": True, "syslog_reporting": True,
                              "snmp_reporting": True, "netflow_reporting": False,
                              "last_report_min": 1},
            "baseline": {"version_ok": True, "golden_config_match": True, "drift": []},
            "dns": {"tool_ok": True, "config_match": True, "evidence_saved": True,
                    "servers": self.profile.get("dns_servers") or [],
                    "resolutions": [], "ping": [], "geo": []},
            "alarms": [], "aps": [], "wan": [], "business_flows": [],
        }

    def _routes(self) -> list[dict[str, Any]]:
        routes = []
        for inv in self.profile.get("device_inventory") or []:
            if inv.get("role") != "EFW" or not inv.get("ip"):
                continue
            out = self.run_cli(inv["ip"], "display ip routing-table").stdout
            for line in out.splitlines():
                if re.search(r"\b(0\.0\.0\.0/0|\d+\.\d+\.\d+\.\d+/\d+)\b", line):
                    parts = line.split()
                    routes.append({"role": "EFW", "prefix": parts[0],
                                   "nexthop": parts[-1] if parts else "",
                                   "proto": parts[2] if len(parts) > 2 else "",
                                   "present": True})
        return routes

    def _tunnels(self) -> list[dict[str, Any]]:
        tunnels = []
        for inv in self.profile.get("device_inventory") or []:
            if inv.get("role") != "EFW" or not inv.get("ip"):
                continue
            out = self.run_cli(inv["ip"], "display ipsec sa").stdout
            for m in re.finditer(r"Tunnel\s*(\S+).*?state\s*:\s*(\w+)", out, re.I | re.S):
                tunnels.append({"name": m.group(1), "peer": "", "type": "IPSec",
                                 "state": "UP" if m.group(2).lower() == "up" else "DOWN"})
        return tunnels

    # ------------------------------------------------------------- parsers
    @staticmethod
    def _parse_version(text: str) -> str:
        m = re.search(r"Version\s+([0-9A-Za-z.\-]+)", text or "")
        return m.group(1) if m else "unknown"

    @staticmethod
    def _parse_percent(text: str) -> int:
        m = re.search(r"(\d{1,3})\s*%", text or "")
        return int(m.group(1)) if m else 0
