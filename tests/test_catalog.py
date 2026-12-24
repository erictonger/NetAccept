"""字典 / 规则数据口径测试：与文档《验收检查字典》核对一致。"""
from collections import Counter

from netaccept.catalog import (
    category_stats,
    load_checks,
    load_profile_fields,
    load_rules,
)


def test_dictionary_has_52_checks():
    checks = load_checks()
    assert len(checks) == 52
    assert len(set(checks)) == 52  # ID 唯一


def test_category_counts_match_source():
    rows = {r["category"]: r for r in category_stats()}
    expected = {
        "高可用": 9,
        "基础检查": 8,
        "DNS": 7,
        "业务测试": 6,
        "割接准备": 6,
        "安全与路由": 5,
        "SD-WAN": 4,
        "无线": 4,
        "接入控制": 3,
    }
    for cat, total in expected.items():
        assert rows[cat]["total"] == total, cat
    assert rows["合计"]["total"] == 52


def test_category_p0_counts():
    rows = {r["category"]: r for r in category_stats()}
    assert rows["高可用"]["p0"] == 2
    assert rows["基础检查"]["p0"] == 4
    assert rows["DNS"]["p0"] == 2
    assert rows["业务测试"]["p0"] == 3
    assert rows["割接准备"]["p0"] == 0
    assert rows["安全与路由"]["p0"] == 4
    assert rows["SD-WAN"]["p0"] == 2
    assert rows["无线"]["p0"] == 1
    assert rows["接入控制"]["p0"] == 1
    assert rows["合计"]["p0"] == 19


def test_mode_and_priority_distribution():
    checks = load_checks()
    modes = Counter(c.mode for c in checks.values())
    assert modes == {"AUTO": 20, "SEMI": 25, "MANUAL": 7}
    prio = Counter(c.priority for c in checks.values())
    assert prio == {"P0": 19, "P1": 24, "P2": 9}


def test_every_auto_check_has_collector():
    for cid, c in load_checks().items():
        if c.mode == "AUTO":
            assert c.collector, f"{cid} 标记 AUTO 但缺少 collector"


def test_rules_reference_existing_checks_and_core_count():
    checks = load_checks()
    rules = load_rules()
    core = [r for r in rules if r.get("origin") == "core-v0.1"]
    assert len(core) == 21  # 忠实来自《验收清单生成规则 v0.1》的 21 条
    for rule in rules:
        assert rule["when"], rule["id"]
        for entry in rule["checks"]:
            assert entry["id"] in checks, f"{rule['id']} 引用了不存在的 {entry['id']}"


def test_profile_fields_loaded():
    fields = load_profile_fields()
    assert len(fields) >= 40
    names = {f["name"] for f in fields}
    assert "has_firewall" in names
    assert "business_flows" in names
