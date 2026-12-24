"""CLI 端到端冒烟测试：通过 main(argv) 验证命令、退出码与产物。"""
import json

from conftest import (
    EXPECTED_STANDARD,
    PROFILE_A01,
)

from netaccept.cli import main


def test_stats(capsys):
    assert main(["stats"]) == 0
    out = capsys.readouterr().out
    assert "52" in out and "AUTO" in out


def test_validate_and_plan(capsys):
    assert main(["validate-profile", "-p", str(PROFILE_A01)]) == 0
    capsys.readouterr()  # 丢弃 validate 的人类可读输出
    assert main(["plan", "-p", str(PROFILE_A01), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert len(data) == 100


def test_run_demo_and_report(tmp_path, capsys):
    out = tmp_path / "run"
    code = main(["run", "-p", str(PROFILE_A01), "-o", str(out), "--demo"])
    assert code == 0  # 有 WARNING 但无 FAIL，退出码仍为 0
    for name in ("run.json", "report-customer.html", "report-internal.html",
                 "report-customer.md", "report-internal.md", "email-summary.txt",
                 "tasks.md"):
        assert (out / name).exists(), name

    # report 子命令可从 run.json 重新生成
    assert main(["report", str(out), "--format", "all"]) == 0
    assert (out / "report-customer.html").exists()


def test_run_without_demo_has_pending_and_zero_fail(tmp_path):
    out = tmp_path / "run2"
    code = main(["run", "-p", str(PROFILE_A01), "-o", str(out)])
    assert code == 0
    data = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert data["counts"]["PENDING"] > 0


def test_replay_gate_exit_code():
    assert main(["replay", "-p", str(PROFILE_A01),
                 "-e", str(EXPECTED_STANDARD)]) == 0


def test_replay_gate_failure_exit_code(tmp_path):
    # C03 未启用汇聚/互联网交换冗余与有线 802.1X，这三项均为 N/A → 覆盖率 0 → 退出码 2
    from conftest import PROFILE_C03
    f = tmp_path / "x.txt"
    f.write_text("HA-DSW-001\nHA-INTSW-001\nACCESS-001\n", encoding="utf-8")
    code = main(["replay", "-p", str(PROFILE_C03), "-e", str(f)])
    assert code == 2


def test_submit_cli_updates_reports(tmp_path):
    out = tmp_path / "run3"
    main(["run", "-p", str(PROFILE_A01), "-o", str(out), "--demo"])
    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    warn_id = next(i["instance_id"] for i in run["instances"]
                   if i["status"] == "PASS_WITH_WARNING")
    code = main(["submit", str(out), warn_id, "--result", "pass",
                 "--note", "CLI 复测通过"])
    assert code == 0
    run2 = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run2["overall"] == "PASS"
