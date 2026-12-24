"""人工回填与总体结论重算测试。"""
import json

import pytest

from conftest import PROFILE_A01

from netaccept.planner import build_plan
from netaccept.profile import load_profile
from netaccept.runner import run_pipeline
from netaccept.submission import recompute_overall, submit_result


def _demo_run(tmp_path):
    profile = load_profile(PROFILE_A01)
    run_pipeline(build_plan(profile), profile, simulate_human=True, out_dir=tmp_path)
    return tmp_path / "run.json"


def test_submit_warning_as_pass_recomputes_overall(tmp_path):
    run_file = _demo_run(tmp_path)
    run = json.loads(run_file.read_text(encoding="utf-8"))
    assert run["overall"] == "PASS_WITH_WARNING"
    warn_id = next(i["instance_id"] for i in run["instances"]
                   if i["status"] == "PASS_WITH_WARNING")

    updated = submit_result(tmp_path, warn_id, "pass", note="现场复测达标",
                           assignee="engineer-1")
    assert updated["overall"] == "PASS"
    again = json.loads(run_file.read_text(encoding="utf-8"))
    target = next(i for i in again["instances"] if i["instance_id"] == warn_id)
    assert target["status"] == "PASS"
    assert target["assignee"] == "engineer-1"


def test_submit_fail_marks_overall_fail(tmp_path):
    run_file = _demo_run(tmp_path)
    run = json.loads(run_file.read_text(encoding="utf-8"))
    a_pass = next(i["instance_id"] for i in run["instances"] if i["status"] == "PASS")
    updated = submit_result(tmp_path, a_pass, "fail", note="复测不达标")
    assert updated["overall"] == "FAIL"


def test_submit_unknown_instance_raises(tmp_path):
    _demo_run(tmp_path)
    with pytest.raises(ValueError):
        submit_result(tmp_path, "NOT-EXIST@X", "pass")


def test_recompute_overall_precedence():
    assert recompute_overall([{"status": "FAIL"}, {"status": "PASS"}]) == "FAIL"
    assert recompute_overall([{"status": "PASS_WITH_WARNING"}]) == "PASS_WITH_WARNING"
    assert recompute_overall([{"status": "PENDING"}]) == "INCOMPLETE"
    assert recompute_overall([{"status": "PASS"}]) == "PASS"
