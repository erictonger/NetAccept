"""NetAccept 命令行：plan / run / report / submit / replay / stats。"""
from __future__ import annotations

import argparse  # noqa: E402
import json
import sys
from pathlib import Path

from . import __version__
from .catalog import category_stats, load_checks
from .planner import build_plan
from .profile import load_profile, validate_profile
from .replay import replay
from .report import render_email, render_html, render_markdown, write_reports
from .runner import run_pipeline
from .submission import submit_result


def _add_profile(p: argparse.ArgumentParser) -> None:
    p.add_argument("-p", "--profile", required=True, help="站点画像 YAML 路径")


def cmd_validate(args: argparse.Namespace) -> int:
    data = _load_yaml(args.profile)
    warnings = validate_profile(data)
    print(f"✓ 画像校验通过：{data.get('site_code')}")
    for w in warnings:
        print(f"  ⚠ {w}")
    return 0


def _load_yaml(path: str):
    import yaml
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def cmd_plan(args: argparse.Namespace) -> int:
    profile = load_profile(args.profile)
    plan = build_plan(profile)
    if args.json:
        print(json.dumps(
            [{"instance_id": i.instance_id, "check_id": i.check_id, "mode": i.mode,
              "priority": i.priority, "layer": i.layer, "rule": i.rule_id,
              "params": i.params, "na_reason": i.na_reason}
             for i in plan.instances], ensure_ascii=False, indent=2))
        return 0
    print(f"站点 {profile.site_code} 的验收计划：{plan.summary()}")
    print(f"{'实例 ID':<34}{'方式':<7}{'级别':<4}{'优先级':<5}检查项")
    print("-" * 96)
    for i in plan.instances:
        tag = "N/A" if i.status.value == "N_A" else ""
        print(f"{i.instance_id:<34}{i.mode:<7}{i.layer:<4}{i.priority:<5}{i.title} {tag}")
        if i.status.value == "N_A" and args.verbose:
            print(f"    └─ {i.na_reason}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    profile = load_profile(args.profile)
    plan = build_plan(profile)
    out = Path(args.out) if args.out else Path("acceptance-runs") / profile.site_code
    faults = list(args.fault or [])
    if args.faults:
        faults += [x.strip() for x in args.faults.split(",") if x.strip()]

    result = run_pipeline(
        plan, profile, connector=args.connector,
        simulate_human=args.simulate_human, out_dir=out, faults=faults or None)

    run_dict = result.to_dict("internal")
    write_reports(run_dict, out)

    c = result.counts()
    print(f"\n✓ 验收执行完成 → {out.resolve()}")
    print(f"  总体结论：{result.overall().value}")
    print(f"  实例 {c['total']}｜通过 {c.get('PASS',0)}｜警告 {c.get('PASS_WITH_WARNING',0)}"
          f"｜不通过 {c.get('FAIL',0)}｜N/A {c.get('N_A',0)}｜待执行 {c.get('PENDING',0)}")
    print(f"  报告：{out/'report-customer.html'}（客户版） / {out/'report-internal.html'}（内部版）")
    print(f"  摘要：{out/'email-summary.txt'}")
    if c.get("PENDING", 0) and not args.simulate_human:
        print(f"  有 {c['PENDING']} 项 SEMI/MANUAL 待完成，任务清单：{out/'tasks.md'}")
    return 1 if result.overall().value == "FAIL" else 0


def cmd_report(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir)
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    if args.format in ("html", "all"):
        (run_dir / "report-customer.html").write_text(render_html(run, "customer"), encoding="utf-8")
        (run_dir / "report-internal.html").write_text(render_html(run, "internal"), encoding="utf-8")
    if args.format in ("md", "all"):
        (run_dir / "report-customer.md").write_text(render_markdown(run, "customer"), encoding="utf-8")
        (run_dir / "report-internal.md").write_text(render_markdown(run, "internal"), encoding="utf-8")
    (run_dir / "email-summary.txt").write_text(render_email(run), encoding="utf-8")
    print(f"✓ 报告已重新生成于 {run_dir.resolve()}")
    return 0


def cmd_submit(args: argparse.Namespace) -> int:
    run = submit_result(args.run_dir, args.instance_id, args.result,
                        note=args.note or "", evidence=args.evidence, assignee=args.assignee or "")
    (Path(args.run_dir) / "report-internal.html").write_text(render_html(run, "internal"), encoding="utf-8")
    (Path(args.run_dir) / "report-customer.html").write_text(render_html(run, "customer"), encoding="utf-8")
    (Path(args.run_dir) / "email-summary.txt").write_text(render_email(run), encoding="utf-8")
    print(f"✓ 已回填 {args.instance_id} = {args.result}；总体 {run['overall']}")
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    res = replay(args.profile, args.expected)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"站点 {res['site']} 反向回放")
        print(f"  历史报告检查项 {len(res['expected_count'])}，命中 {len(res['matched'])}，"
              f"覆盖率 {res['coverage_rate']*100:.1f}%（门槛 {res['threshold']*100:.0f}%）")
        print(f"  缺失（模型缺口）：{res['missing'] or '无'}")
        print(f"  多余（计划生成但历史未列）：{res['extra'] or '无'}")
        print("  门槛判定：", "通过 ✓" if res["passed_gate"] else "未达标 ✗")
    return 0 if res["passed_gate"] else 2


def cmd_stats(args: argparse.Namespace) -> int:
    checks = load_checks()
    print(f"标准检查字典 v0.1：{len(checks)} 项")
    print(f"{'分类':<8}{'数量':>4}{'P0':>4}")
    for row in category_stats():
        print(f"{row['category']:<8}{row['total']:>4}{row['p0']:>4}")
    modes = {}
    for c in checks.values():
        modes[c.mode] = modes.get(c.mode, 0) + 1
    print("执行方式：", modes)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="netaccept",
                                      description="网络建设后验收的标准化与自动化框架")
    parser.add_argument("--version", action="version", version=f"netaccept {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("validate-profile", help="校验站点画像")
    _add_profile(p)
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("plan", help="生成验收计划（不执行）")
    _add_profile(p)
    p.add_argument("--json", action="store_true")
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("run", help="执行验收流水线并生成报告")
    _add_profile(p)
    p.add_argument("-o", "--out", help="运行产物目录（默认 acceptance-runs/<site>）")
    p.add_argument("--connector", choices=["mock", "ssh"], default="mock")
    p.add_argument("--simulate-human", "--demo", dest="simulate_human", action="store_true",
                   help="用模拟证据完成 SEMI/MANUAL 项（离线演示）")
    p.add_argument("--fault", action="append", help="注入故障，可多次；如 weak_ap:AP-23@F2")
    p.add_argument("--faults", help="逗号分隔的故障列表")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("report", help="从 run.json 重新生成报告")
    p.add_argument("run_dir")
    p.add_argument("--format", choices=["html", "md", "all"], default="all")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("submit", help="回填人工/半自动结果与证据")
    p.add_argument("run_dir")
    p.add_argument("instance_id")
    p.add_argument("--result", required=True, choices=["pass", "warning", "fail", "na"])
    p.add_argument("--note", default="")
    p.add_argument("--evidence", help="证据文件路径（截图/照片/日志）")
    p.add_argument("--assignee", default="")
    p.set_defaults(func=cmd_submit)

    p = sub.add_parser("replay", help="历史项目反向回放，计算规则覆盖率")
    _add_profile(p)
    p.add_argument("-e", "--expected", required=True, help="历史报告实际 Check ID 清单")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_replay)

    p = sub.add_parser("stats", help="查看字典分类 / 自动化统计")
    p.set_defaults(func=cmd_stats)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
