"""验收流水线：计划实例 → 分级执行 → 证据归档 → 结果汇总。"""
from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from .catalog import load_checks
from .connectors import get_connector
from .executors.collectors import COLLECTORS
from .executors.human_sim import simulate as simulate_human
from .models import CheckInstance, CheckStatus, Evidence, RunResult, SiteProfile
from .planner import Plan


def _now() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def run_pipeline(
    plan: Plan,
    profile: SiteProfile,
    connector: str = "mock",
    simulate_human: bool = False,
    out_dir: str | Path | None = None,
    faults: list[str] | None = None,
) -> RunResult:
    checks = load_checks()
    out = Path(out_dir) if out_dir else None
    if out:
        out.mkdir(parents=True, exist_ok=True)

    conn = get_connector(connector, profile, faults=faults)
    facts = conn.facts() if hasattr(conn, "facts") else {}

    result = RunResult(site=profile, instances=plan.instances, connector=conn.name)

    for inst in plan.instances:
        if inst.status == CheckStatus.NA:
            # 显式 N/A 也留一条判定说明作为审计证据
            ev = Evidence(kind="note", title="N/A 判定依据",
                          content=f"规则 {inst.rule_id}：{inst.na_reason}", source="rule-engine")
            if out:
                ev.save(out, inst.instance_id)
            inst.add_evidence(ev)
            inst.finished_at = _now()
            continue

        inst.started_at = _now()
        check = checks[inst.check_id]

        if inst.mode == "AUTO":
            _run_auto(inst, check, profile, facts, conn.name, out)
        elif simulate_human:
            _run_simulated_human(inst, profile, facts, out)
        else:
            _pend_human_task(inst, check)

        inst.finished_at = _now()

    if out:
        result.dump_json(out / "run.json", audience="internal")
        _write_tasks(out, result)
    return result


def _attach(inst: CheckInstance, verdict, source: str, out: Path | None) -> None:
    ev = Evidence(kind=verdict.evidence_kind, title=verdict.evidence_title,
                  content=verdict.raw, source=source)
    if out:
        ev.save(out, inst.instance_id)
    inst.add_evidence(ev)
    inst.status = verdict.status
    inst.measured = verdict.measured
    inst.detail.update(verdict.detail)


def _run_auto(inst: CheckInstance, check, profile, facts, conn_name, out) -> None:
    collector_key = check.collector
    fn = COLLECTORS.get(collector_key or "")
    if fn is None:
        # 字典声明了 AUTO 但暂未实现执行器：保持待办并明确提示，不允许无证据判 PASS
        inst.status = CheckStatus.PENDING
        inst.detail["task"] = {"reason": f"执行器 {collector_key} 尚未实现",
                               "method": check.method, "expected": check.expected}
        return
    verdict = fn(inst, profile, facts)
    # 证据先于结论：AUTO 判定必须带原始输出
    if not verdict.raw:
        verdict = type(verdict)(CheckStatus.FAIL, verdict.measured, verdict.expected,
                                raw="", **verdict.detail)
    _attach(inst, verdict, conn_name, out)


def _run_simulated_human(inst: CheckInstance, profile, facts, out) -> None:
    verdict = simulate_human(inst, profile, facts)
    _attach(inst, verdict, "human-simulator", out)


def _pend_human_task(inst: CheckInstance, check) -> None:
    inst.status = CheckStatus.PENDING
    inst.detail["task"] = {
        "instruction": check.method,
        "expected": check.expected,
        "evidence_required": check.evidence_required,
        "target": check.target,
        "params": inst.params,
        "steps": [
            "按验证方法采集数据 / 执行操作",
            "对照预期结果判定 PASS / WARNING / FAIL",
            "上传证据（CLI 输出 / 截图 / 照片 / 探测日志）并填写异常说明",
        ],
    }


def _write_tasks(out: Path, result: RunResult) -> None:
    pending = [i for i in result.instances if i.status == CheckStatus.PENDING]
    lines = ["# 待人工 / 半自动完成任务", ""]
    if not pending:
        lines.append("无待办任务。")
    for i in pending:
        task = i.detail.get("task", {})
        lines += [
            f"## [{i.mode}/{i.priority}] {i.instance_id} {i.title}",
            f"- 对象：{task.get('target', i.category_l2)}",
            f"- 参数：{i.params}",
            f"- 操作：{task.get('instruction', '')}",
            f"- 预期：{task.get('expected', '')}",
            f"- 证据：{task.get('evidence_required', '')}",
            "",
        ]
    (out / "tasks.md").write_text("\n".join(lines), encoding="utf-8")
