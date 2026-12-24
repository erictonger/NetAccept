"""内外双受众报告测试：客户版不得泄露内部编码 / 规则 / 参数 / 证据路径。"""
import re

from conftest import PROFILE_A01

from netaccept.models import CheckStatus
from netaccept.planner import build_plan
from netaccept.profile import load_profile
from netaccept.report import render_email, render_html, render_markdown
from netaccept.runner import run_pipeline

# 形如 WLAN-002 / HA-FW-001 / BIZ-004 的内部检查编码
CHECK_ID_RE = re.compile(r"[A-Z]{2,}(?:-[A-Z]+)?-\d{3}")
RULE_ID_RE = re.compile(r"RULE-[A-Z0-9-]+")
INTERNAL_TOKENS = ["check_id", "rule_id", "instance_id", "evidence/", "collector",
                   "证据 0 份", "证据 1 份"]


def _run(tmp_path):
    profile = load_profile(PROFILE_A01)
    return run_pipeline(build_plan(profile), profile,
                        simulate_human=True, out_dir=tmp_path)


def test_customer_html_has_no_internal_codes(tmp_path):
    result = _run(tmp_path)
    html_c = render_html(result.to_dict("internal"), "customer")
    assert not CHECK_ID_RE.search(html_c), CHECK_ID_RE.search(html_c).group(0)
    assert not RULE_ID_RE.search(html_c)
    for token in INTERNAL_TOKENS:
        assert token not in html_c, token
    # 客户版仍应呈现可读结论
    assert "RSSI" in html_c
    assert "通过" in html_c


def test_customer_markdown_has_no_internal_codes(tmp_path):
    result = _run(tmp_path)
    md_c = render_markdown(result.to_dict("internal"), "customer")
    assert not CHECK_ID_RE.search(md_c)
    assert not RULE_ID_RE.search(md_c)
    for token in ("check_id", "rule_id", "evidence/"):
        assert token not in md_c


def test_internal_html_keeps_traceability(tmp_path):
    result = _run(tmp_path)
    html_i = render_html(result.to_dict("internal"), "internal")
    assert "WLAN-002" in html_i
    assert "RULE-WLAN-RSSI" in html_i
    assert "证据" in html_i


def test_customer_projection_dict_is_clean(tmp_path):
    import json
    result = _run(tmp_path)
    customer = result.to_dict("customer")
    for item in customer["instances"]:
        assert set(item) == {"category", "item", "status", "result", "note"}
    # 整个客户投影 JSON 都不得出现内部检查编码 / 规则号
    blob = json.dumps(customer, ensure_ascii=False)
    assert not CHECK_ID_RE.search(blob)
    assert not RULE_ID_RE.search(blob)
    # N/A 实例不应出现在客户投影中
    assert all(it["status"] != "N_A" for it in customer["instances"])


def test_customer_report_hides_na_rows(tmp_path):
    result = _run(tmp_path)
    internal = result.to_dict("internal")
    na_titles = [i["title"] for i in internal["instances"] if i["status"] == "N_A"]
    active_title = next(i["title"] for i in internal["instances"]
                        if i["status"] == "PASS")
    assert na_titles  # A01 确实存在 N/A 项
    md_c = render_markdown(internal, "customer")
    html_c = render_html(internal, "customer")
    for title in na_titles:
        assert title not in md_c
        assert title not in html_c
    assert active_title in md_c


def test_email_summary_lists_warning(tmp_path):
    result = _run(tmp_path)
    email = render_email(result.to_dict("internal"))
    assert "PASS WITH WARNING" in email
    assert "AP-23" in email
    assert "不阻断偏差" in email


def test_overall_enum_values_stable():
    # 对外状态码口径冻结，避免报告/下游解析漂移
    assert CheckStatus.WARNING.value == "PASS_WITH_WARNING"
    assert CheckStatus.NA.value == "N_A"
