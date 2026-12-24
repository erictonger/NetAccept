"""清单生成引擎测试：全量覆盖、维度展开、显式 N/A。"""
from conftest import PROFILE_A01, PROFILE_B02, PROFILE_C03

from netaccept.models import CheckStatus, SiteProfile
from netaccept.planner import build_plan
from netaccept.profile import load_profile


def _plan(path):
    return build_plan(load_profile(path))


def test_all_52_checks_covered_for_every_example():
    for path in (PROFILE_A01, PROFILE_B02, PROFILE_C03):
        plan = _plan(path)
        ids = {i.check_id for i in plan.instances}
        assert len(ids) == 52, path


def test_standard_site_expansion_counts():
    plan = _plan(PROFILE_A01)
    assert len(plan.instances) == 100
    # 5 区域 × 2 SSID = 10 条 WLAN-001
    assert len(plan.by_check("WLAN-001")) == 10
    # 每条实例都有稳定身份后缀，且实例 ID 唯一
    ids = [i.instance_id for i in plan.instances]
    assert len(ids) == len(set(ids))
    wlan_ids = [i.instance_id for i in plan.by_check("WLAN-001")]
    assert any(x.startswith("WLAN-001@") for x in wlan_ids)


def test_cross_border_parameterized_flows():
    plan = _plan(PROFILE_B02)
    assert len(plan.by_check("BIZ-004")) == 3      # 3 条业务流
    assert len(plan.by_check("SDWAN-004")) == 3   # 3 spoke 两两组合
    assert len(plan.by_check("ACCESS-003")) == 2   # 2 条特殊出口策略


def test_lightweight_plan_builds():
    plan = _plan(PROFILE_C03)
    assert plan.summary()["covered_checks"] == 52
    # 轻量画像：DNS / 有线接入 / Guest 等整体 N/A
    na_ids = {i.check_id for i in plan.na_instances()}
    assert "DNS-001" in na_ids
    assert "ACCESS-001" in na_ids


def test_no_firewall_produces_exact_seven_fw_na():
    profile = SiteProfile({
        "site_code": "NO-FW",
        "device_inventory": [{"role": "CSW", "name": "SW1", "count": 1}],
        "has_firewall": False,
        "csw_redundancy": "none",
        "wan_count": 1,
        "internet_access_required": True,
        "rack_photo_required": True,
    })
    plan = build_plan(profile)
    fw_na = sorted({
        i.check_id for i in plan.instances
        if i.status == CheckStatus.NA and i.check_id.startswith(("FW-", "HA-FW-"))
    })
    assert fw_na == [
        "FW-001", "FW-002", "FW-003", "FW-004", "FW-005",
        "HA-FW-001", "HA-FW-002",
    ]


def test_na_carries_reason_and_rule_trace():
    plan = _plan(PROFILE_C03)
    na = [i for i in plan.instances if i.status == CheckStatus.NA]
    assert na
    for inst in na:
        assert inst.na_reason
        assert inst.rule_id.startswith("RULE-")


def test_rule_trace_records_each_rule():
    plan = _plan(PROFILE_A01)
    assert len(plan.rule_trace) >= 30
    for trace in plan.rule_trace:
        assert {"rule_id", "matched", "generated", "na"} <= set(trace)
