"""站点画像加载与校验。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .catalog import load_profile_fields
from .models import SiteProfile


class ProfileError(ValueError):
    pass


def load_profile(path: str | Path) -> SiteProfile:
    p = Path(path)
    if not p.exists():
        raise ProfileError(f"画像文件不存在: {p}")
    with p.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ProfileError("画像文件顶层必须是键值映射")
    validate_profile(data)
    return SiteProfile(data=data)


def validate_profile(data: dict[str, Any], strict: bool = False) -> list[str]:
    """校验必填字段，返回警告列表。strict 时缺必填直接抛错。"""
    fields = {f["name"]: f for f in load_profile_fields()}
    errors: list[str] = []
    warnings: list[str] = []

    for name, meta in fields.items():
        if meta.get("required") and name not in data:
            msg = f"缺少必填画像字段: {name}（{meta.get('label', '')}）"
            errors.append(msg)

    if errors and strict:
        raise ProfileError("; ".join(errors))

    # 类型 / 一致性的轻量校验
    if data.get("has_wlan") and not data.get("ssids"):
        warnings.append("has_wlan=true 但未提供 ssids，WLAN-001 将无法展开实例")
    if data.get("has_wlan") and data.get("rssi_test_required") and not data.get("rssi_threshold_dbm"):
        warnings.append("要求 RSSI 测试但未设置 rssi_threshold_dbm，将使用默认 -65 dBm")
    if data.get("business_flows"):
        for i, bf in enumerate(data["business_flows"]):
            for key in ("flow_id", "source", "destination"):
                if key not in bf:
                    warnings.append(f"business_flows[{i}] 缺少 {key}")
    if data.get("has_firewall") and data.get("firewall_ha") and not data.get("device_inventory"):
        warnings.append("防火墙 HA 场景建议在 device_inventory 中登记两台 EFW")

    return warnings
