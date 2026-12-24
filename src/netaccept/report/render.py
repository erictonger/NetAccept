"""把 RunResult 字典渲染为 HTML / Markdown / 邮件摘要。

``audience="customer"`` 时只保留服务结果与达标结论，剔除 Check ID、规则、
画像参数、原始证据路径等内部信息（对应博客原则 8：内外版本分离）。
"""
from __future__ import annotations

import html
from pathlib import Path
from typing import Any

STATUS_LABEL = {
    "PASS": "通过",
    "PASS_WITH_WARNING": "警告通过",
    "FAIL": "不通过",
    "N_A": "不适用",
    "PENDING": "待执行",
    "RUNNING": "执行中",
    "INCOMPLETE": "未完成",
}
OVERALL_LABEL = {
    "PASS": "PASS · 全部达标",
    "PASS_WITH_WARNING": "PASS WITH WARNING · 主体达标",
    "FAIL": "FAIL · 存在不达标项",
    "INCOMPLETE": "INCOMPLETE · 存在待完成项",
}
_STATUS_COLOR = {
    "PASS": ("#15803D", "#E7F6EC", "#16A34A"),
    "PASS_WITH_WARNING": ("#B45309", "#FDF3E2", "#F59E0B"),
    "FAIL": ("#B91C1C", "#FDECEC", "#DC2626"),
    "N_A": ("#475569", "#EEF2F7", "#94A3B8"),
    "PENDING": ("#1D4ED8", "#EAF1FF", "#2F6BFF"),
    "INCOMPLETE": ("#1D4ED8", "#EAF1FF", "#2F6BFF"),
}
CATEGORY_ORDER = ["基础检查", "高可用", "安全与路由", "SD-WAN", "DNS", "无线",
                  "接入控制", "业务测试", "割接准备"]


def _esc(v: Any) -> str:
    return html.escape("" if v is None else str(v))


def _title(it: dict) -> str:
    return it.get("item") or it.get("title") or it.get("check_id") or ""


def _result_text(it: dict) -> str:
    return it.get("result") or it.get("measured") or it.get("note") or it.get("conclusion_note") or ""


def _group(instances: list[dict]) -> list[tuple[str, list[dict]]]:
    groups: dict[str, list[dict]] = {}
    for ins in instances:
        groups.setdefault(ins.get("category", ins.get("category_l1", "其他")), []).append(ins)
    ordered = [c for c in CATEGORY_ORDER if c in groups] + \
              [c for c in groups if c not in CATEGORY_ORDER]
    return [(c, groups[c]) for c in ordered]


# ---------------------------------------------------------------- Markdown
def render_markdown(run: dict[str, Any], audience: str = "internal") -> str:
    site = run["site"]
    overall = run["overall"]
    counts = run["counts"]
    lines = [
        f"# 上线前健康检查报告（{'内部审计版' if audience == 'internal' else '客户版'}）",
        "",
        f"- 站点：{site.get('site_code')}　租户：{site.get('tenant_name')}　区域：{site.get('region')}",
        f"- 生成时间：{run.get('generated_at')}　总体结论：**{OVERALL_LABEL.get(overall, overall)}**",
        f"- 实例统计：共 {counts['total']}；通过 {counts.get('PASS', 0)}，"
        f"警告 {counts.get('PASS_WITH_WARNING', 0)}，不通过 {counts.get('FAIL', 0)}，"
        f"不适用 {counts.get('N_A', 0)}，待执行 {counts.get('PENDING', 0)}",
        "",
    ]
    if audience == "internal":
        lines += [f"- 框架版本：{run.get('framework_version')}；连接器：{run.get('connector')}", ""]

    for cat, items in _group(run["instances"]):
        lines.append(f"## {cat}")
        lines.append("")
        if audience == "customer":
            lines.append("| 检查项 | 结果 | 说明 |")
            lines.append("|---|---|---|")
            for it in items:
                if it["status"] == "N_A":
                    continue
                lines.append(f"| {_esc(_title(it))} | {STATUS_LABEL.get(it['status'], it['status'])} "
                             f"| {_esc(_result_text(it))} |")
        else:
            lines.append("| 实例 | ID | 方式 | 优先级 | 状态 | 实测 | 规则 |")
            lines.append("|---|---|---|---|---|---|---|")
            for it in items:
                lines.append(
                    f"| {_esc(it['instance_id'])} | {_esc(it['check_id'])} | {it['mode']} | "
                    f"{it['priority']} | {STATUS_LABEL.get(it['status'], it['status'])} | "
                    f"{_esc(it.get('measured', ''))} | {_esc(it.get('rule_id', ''))} |")
        lines.append("")

    if audience == "internal":
        lines += ["## 证据清单", ""]
        for it in run["instances"]:
            for ev in it.get("evidence", []):
                lines.append(f"- `{it['instance_id']}` {ev['kind']}：{ev.get('path') or ev.get('title')}")
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------- HTML
def render_html(run: dict[str, Any], audience: str = "internal") -> str:
    site = run["site"]
    overall = run["overall"]
    counts = run["counts"]
    color, bg, _ = _STATUS_COLOR.get(overall, _STATUS_COLOR["PENDING"])
    badge = OVERALL_LABEL.get(overall, overall)

    cards = [
        ("检查实例", counts["total"], "#0F2447"),
        ("通过", counts.get("PASS", 0), "#15803D"),
        ("警告", counts.get("PASS_WITH_WARNING", 0), "#B45309"),
        ("不通过", counts.get("FAIL", 0), "#B91C1C"),
        ("不适用", counts.get("N_A", 0), "#475569"),
    ]
    if audience == "internal":
        cards.append(("待执行", counts.get("PENDING", 0), "#1D4ED8"))
    cards_html = "".join(
        f'<div class="stat"><div class="num" style="color:{c}">{v}</div><div class="lbl">{k}</div></div>'
        for k, v, c in cards)

    sections = []
    for cat, items in _group(run["instances"]):
        rows = []
        visible = [it for it in items if not (audience == "customer" and it["status"] == "N_A")]
        n_pass = sum(1 for i in items if i["status"] == "PASS")
        n_warn = sum(1 for i in items if i["status"] == "PASS_WITH_WARNING")
        n_fail = sum(1 for i in items if i["status"] == "FAIL")
        for it in visible:
            st = it["status"]
            tc, tbg, dot = _STATUS_COLOR.get(st, _STATUS_COLOR["PENDING"])
            if audience == "customer":
                result = _result_text(it)
                rows.append(
                    f'<tr><td class="name">{_esc(_title(it))}</td>'
                    f'<td><span class="pill" style="color:{tc};background:{tbg}">'
                    f'<i style="background:{dot}"></i>{STATUS_LABEL.get(st, st)}</span></td>'
                    f'<td class="res">{_esc(result)}</td></tr>')
            else:
                params = _esc("，".join(f"{k}={v}" for k, v in (it.get("params") or {}).items()))
                ev_n = len(it.get("evidence", []))
                rows.append(
                    f'<tr><td><div class="name">{_esc(it["title"])}</div>'
                    f'<div class="sub">{_esc(it["check_id"])} · {it["mode"]} · {it["priority"]}'
                    f' · {_esc(it.get("rule_id", ""))}</div>'
                    f'<div class="sub params">{params}</div></td>'
                    f'<td><span class="pill" style="color:{tc};background:{tbg}">'
                    f'<i style="background:{dot}"></i>{STATUS_LABEL.get(st, st)}</span></td>'
                    f'<td class="res">{_esc(it.get("measured") or it.get("na_reason") or "")}'
                    f'<div class="sub">证据 {ev_n} 份</div></td></tr>')
        sub = f'<span class="cat-count">通过 {n_pass}'
        if n_warn:
            sub += f' · <b style="color:#B45309">警告 {n_warn}</b>'
        if n_fail:
            sub += f' · <b style="color:#B91C1C">不通过 {n_fail}</b>'
        sub += "</span>"
        sections.append(
            f'<section class="card"><div class="cat-head"><h2>{_esc(cat)}</h2>{sub}</div>'
            f'<table><thead><tr><th style="width:46%">检查项</th><th style="width:14%">结论</th>'
            f'<th>结果 / 实测</th></tr></thead><tbody>{"".join(rows)}</tbody></table></section>')

    footnote = ("本报告由 NetAccept 自动生成，结论可回溯至原始证据。"
                if audience == "customer"
                else f"NetAccept {run.get('framework_version')} · 连接器 {run.get('connector')} · 内部审计版，含规则与原始证据")

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>上线前健康检查报告 · {_esc(site.get('site_code'))}</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;
background:#EEF3FC;color:#1F2937;line-height:1.6;padding:32px 16px}}
.wrap{{max-width:1080px;margin:0 auto}}
.hero{{background:linear-gradient(120deg,#0F2447,#1D4ED8);color:#fff;border-radius:22px;
padding:34px 40px;display:flex;justify-content:space-between;align-items:center;gap:20px;flex-wrap:wrap}}
.hero h1{{font-size:30px;font-weight:900;letter-spacing:.5px}}
.hero .meta{{color:#C4D4F2;font-size:14px;margin-top:8px}}
.badge{{border:1.5px solid {color};background:rgba(255,255,255,.1);color:#fff;border-radius:16px;
padding:14px 24px;text-align:center;font-weight:900;font-size:18px;white-space:nowrap}}
.stats{{display:grid;grid-template-columns:repeat({len(cards)},1fr);gap:14px;margin:22px 0}}
.stat{{background:#fff;border:1px solid #E4EBF6;border-radius:16px;padding:18px;text-align:center;
box-shadow:0 8px 26px rgba(15,36,71,.06)}}
.num{{font-size:32px;font-weight:900}}.lbl{{font-size:13px;color:#71809A;margin-top:2px}}
.card{{background:#fff;border:1px solid #E4EBF6;border-radius:18px;padding:22px 26px;margin-bottom:20px;
box-shadow:0 8px 26px rgba(15,36,71,.05)}}
.cat-head{{display:flex;align-items:baseline;justify-content:space-between;margin-bottom:12px}}
h2{{font-size:20px;color:#0F2447}}.cat-count{{font-size:13px;color:#64748B}}
table{{width:100%;border-collapse:collapse;font-size:14px}}
th{{text-align:left;color:#64748B;font-size:12.5px;font-weight:700;padding:8px 10px;
border-bottom:2px solid #EDF1F8}}
td{{padding:12px 10px;border-bottom:1px solid #F0F4FA;vertical-align:top}}
tr:last-child td{{border-bottom:none}}
.name{{font-weight:700;color:#1E293B}}.sub{{font-size:12px;color:#94A3B8;margin-top:3px}}
.params{{font-family:ui-monospace,Menlo,monospace;font-size:11.5px;color:#94A3B8}}
.res{{color:#334155;font-size:13.5px}}
.pill{{display:inline-flex;align-items:center;gap:7px;font-size:12.5px;font-weight:800;
padding:4px 12px;border-radius:999px;white-space:nowrap}}
.pill i{{width:8px;height:8px;border-radius:50%;display:inline-block}}
.foot{{text-align:center;color:#9AA7BC;font-size:12.5px;margin:26px 0 10px}}
@media(max-width:720px){{.stats{{grid-template-columns:repeat(2,1fr)}}}}
</style></head><body><div class="wrap">
  <div class="hero">
    <div><h1>上线前健康检查报告</h1>
    <div class="meta">{_esc(site.get('tenant_name'))} · {_esc(site.get('site_code'))} · {_esc(site.get('region'))}
      ｜ 生成于 {_esc(run.get('generated_at'))}</div></div>
    <div class="badge" style="border-color:rgba(255,255,255,.55)">{_esc(badge)}</div>
  </div>
  <div class="stats">{cards_html}</div>
  {"".join(sections)}
  <div class="foot">{_esc(footnote)}</div>
</div></body></html>"""


# ---------------------------------------------------------------- email
def render_email(run: dict[str, Any]) -> str:
    counts = run["counts"]
    warns = [i for i in run["instances"] if i["status"] == "PASS_WITH_WARNING"]
    fails = [i for i in run["instances"] if i["status"] == "FAIL"]
    pend = [i for i in run["instances"] if i["status"] == "PENDING"]
    site = run["site"]
    lines = [
        f"【上线验收结论】{site.get('tenant_name')} / {site.get('site_code')}",
        f"总体结论：{OVERALL_LABEL.get(run['overall'], run['overall'])}",
        f"统计：共 {counts['total']} 项实例，通过 {counts.get('PASS',0)}，"
        f"警告 {counts.get('PASS_WITH_WARNING',0)}，不通过 {counts.get('FAIL',0)}，"
        f"不适用 {counts.get('N_A',0)}。",
    ]
    if fails:
        lines.append("需整改：")
        lines += [f"  - [{i.get('category_l1')}] {i.get('title')}：{i.get('measured','')}" for i in fails]
    if warns:
        lines.append("不阻断偏差（建议优化）：")
        lines += [f"  - [{i.get('category_l1')}] {i.get('title')}：{i.get('measured','')}" for i in warns]
    if pend:
        lines.append(f"另有 {len(pend)} 项现场/半自动任务待完成，详见任务清单。")
    if not fails and not warns and not pend:
        lines.append("所有适用检查均达标，可进入验收签署。")
    return "\n".join(lines)


def write_reports(run: dict[str, Any], out_dir: str | Path) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {}
    for audience in ("internal", "customer"):
        suffix = "internal" if audience == "internal" else "customer"
        (out / f"report-{suffix}.md").write_text(render_markdown(run, audience), encoding="utf-8")
        (out / f"report-{suffix}.html").write_text(render_html(run, audience), encoding="utf-8")
        paths[suffix] = out / f"report-{suffix}.html"
    (out / "email-summary.txt").write_text(render_email(run), encoding="utf-8")
    return paths
