"""设备 / 平台连接器。

- :class:`MockConnector`：离线确定性模拟器，用于演示、测试与无设备环境；
- :class:`SSHConnector`：基于 netmiko 的只读 CLI 采集（可选依赖 ``netaccept[ssh]``）。

新增真实平台（API / 监控系统）时，实现 :class:`Connector` 接口并返回统一 facts 即可，
执行器与判定逻辑无需改动。
"""
from __future__ import annotations

from ..models import SiteProfile
from .base import CommandResult, Connector
from .mock import MockConnector


def get_connector(name: str, profile: SiteProfile, faults: list[str] | None = None) -> Connector:
    name = (name or "mock").lower()
    if name == "mock":
        return MockConnector(profile, faults=faults)
    if name in ("ssh", "netmiko"):
        from .ssh import SSHConnector  # 延迟导入，避免无 netmiko 环境报错
        return SSHConnector(profile)
    raise ValueError(f"未知连接器: {name}（支持 mock / ssh）")


__all__ = ["Connector", "CommandResult", "MockConnector", "get_connector"]
