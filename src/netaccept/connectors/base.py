"""连接器抽象与统一事实模型。"""
from __future__ import annotations

import abc
import dataclasses
from typing import Any

from ..models import SiteProfile


@dataclasses.dataclass
class CommandResult:
    target: str
    command: str
    rc: int
    stdout: str
    stderr: str = ""

    @property
    def ok(self) -> bool:
        return self.rc == 0


class Connector(abc.ABC):
    """所有连接器的统一接口。

    ``facts()`` 返回与具体设备厂商无关的结构化事实字典，执行器只依赖 facts，
    从而把「怎么采」与「怎么判」解耦。
    """

    name: str = "base"

    def __init__(self, profile: SiteProfile) -> None:
        self.profile = profile

    @abc.abstractmethod
    def facts(self) -> dict[str, Any]:
        """采集并返回结构化站点事实。"""

    def run_cli(self, target: str, command: str) -> CommandResult:
        """可选：执行一条只读命令，供需要原始文本证据的场景使用。"""
        raise NotImplementedError(f"{self.name} 不支持 run_cli")
