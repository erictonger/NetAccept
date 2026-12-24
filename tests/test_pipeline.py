"""分级执行流水线、故障注入与证据落盘测试。"""
import json

from conftest import PROFILE_A01

from netaccept.models import CheckStatus
from netaccept.planner import build_plan
from netaccept.profile import load_profile
from netaccept.runner import run_pipeline


def test_demo_run_reproduces_weak_ap_warning(tmp_path):
    profile = load_profile(PROFILE_A01)
    result = run_pipeline(
        build_plan(profile), profile, connector="mock",
        simulate_human=True, out_dir=tmp_path)

    assert result.overall() == CheckStatus.WARNING
    warns = [i for i in result.instances if i.status == CheckStatus.WARNING]
    assert len(warns) == 1
    w = warns[0]
    assert w.instance_id == "WLAN-002@F2"
    assert "AP-23" in w.measured
    assert "-72" in w.measured

    counts = result.counts()
    assert counts["PASS"] == 96
    assert counts["PASS_WITH_WARNING"] == 1
    assert counts["N_A"] == 3
    assert counts["FAIL"] == 0


def test_evidence_and_run_json_persisted(tmp_path):
    profile = load_profile(PROFILE_A01)
    run_pipeline(build_plan(profile), profile, simulate_human=True, out_dir=tmp_path)

    run_json = tmp_path / "run.json"
    assert run_json.exists()
    data = json.loads(run_json.read_text(encoding="utf-8"))
    assert data["framework"] == "netaccept"
    assert data["overall"] == "PASS_WITH_WARNING"

    # 每条非 N/A 实例都应有证据文件，且路径真实存在
    for inst in data["instances"]:
        if inst["status"] == "N_A":
            continue
        assert inst["evidence"], inst["instance_id"]
        for ev in inst["evidence"]:
            assert ev["path"]
            assert (tmp_path / ev["path"]).exists()
            assert ev["sha256"]


def test_non_demo_leaves_human_tasks_pending(tmp_path):
    profile = load_profile(PROFILE_A01)
    result = run_pipeline(build_plan(profile), profile,
                         simulate_human=False, out_dir=tmp_path)
    pending = [i for i in result.instances if i.status == CheckStatus.PENDING]
    assert pending  # SEMI/MANUAL 不会被自动判通过
    tasks = (tmp_path / "tasks.md").read_text(encoding="utf-8")
    assert "待人工" in tasks
    assert pending[0].instance_id in tasks


def test_na_instances_also_have_audit_note(tmp_path):
    profile = load_profile(PROFILE_A01)
    result = run_pipeline(build_plan(profile), profile, out_dir=tmp_path)
    na = [i for i in result.instances if i.status == CheckStatus.NA]
    assert na
    for inst in na:
        assert inst.evidence and inst.evidence[0].kind == "note"
