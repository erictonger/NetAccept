"""历史反向回放覆盖率与门槛测试。"""
from conftest import (
    EXPECTED_CROSS_BORDER,
    EXPECTED_LIGHTWEIGHT,
    EXPECTED_STANDARD,
    PROFILE_A01,
    PROFILE_B02,
    PROFILE_C03,
)

from netaccept.replay import load_expected, replay


def test_all_three_archetypes_meet_gate():
    for profile, expected in (
        (PROFILE_A01, EXPECTED_STANDARD),
        (PROFILE_B02, EXPECTED_CROSS_BORDER),
        (PROFILE_C03, EXPECTED_LIGHTWEIGHT),
    ):
        res = replay(profile, expected)
        assert res["coverage_rate"] == 1.0, (profile, res["missing"])
        assert res["passed_gate"] is True
        assert res["missing"] == []


def test_expected_loader_supports_csv_and_comments(tmp_path):
    f = tmp_path / "exp.txt"
    f.write_text("# 注释\nFW-001,防火墙\n\nDNS-001\n", encoding="utf-8")
    assert load_expected(f) == {"FW-001", "DNS-001"}


def test_gate_fails_when_many_missing(tmp_path):
    # 故意给一份大量历史项的清单，而轻量画像不启用这些能力
    f = tmp_path / "big.txt"
    f.write_text("\n".join(f"ACCESS-{i:03d}" for i in range(1, 4))
                  + "\nHA-DSW-001\nHA-INTSW-002\n", encoding="utf-8")
    res = replay(PROFILE_C03, f)
    assert res["coverage_rate"] < 0.8
    assert res["passed_gate"] is False
    assert set(res["missing"]) == {"ACCESS-001", "ACCESS-002", "ACCESS-003",
                                    "HA-DSW-001", "HA-INTSW-002"}


def test_replay_reports_extra_stricter_checks():
    res = replay(PROFILE_A01, EXPECTED_STANDARD)
    # 新字典比历史口径更严：会多出割接/接入等历史未单列项
    assert "CUTOVER-001" in res["extra"]
