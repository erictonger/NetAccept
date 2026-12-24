"""把人工 / 半自动结果回填到一次运行（run.json），并归档证据文件。"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

from .models import CheckStatus

_STATUS_MAP = {
    "pass": CheckStatus.PASS.value,
    "warning": CheckStatus.WARNING.value,
    "warn": CheckStatus.WARNING.value,
    "fail": CheckStatus.FAIL.value,
    "na": CheckStatus.NA.value,
}


def submit_result(run_dir: str | Path, instance_id: str, result: str,
                  note: str = "", evidence: str | Path | None = None,
                  assignee: str = "") -> dict[str, Any]:
    run_dir = Path(run_dir)
    run_file = run_dir / "run.json"
    run = json.loads(run_file.read_text(encoding="utf-8"))

    matches = [i for i in run["instances"] if i["instance_id"] == instance_id]
    if not matches:
        # 允许用 check_id 定位（仅当唯一实例）
        matches = [i for i in run["instances"] if i["check_id"] == instance_id]
    if len(matches) != 1:
        raise ValueError(f"实例 {instance_id} 命中 {len(matches)} 条，请使用完整 instance_id")
    inst = matches[0]
    status = _STATUS_MAP.get(result.lower())
    if not status:
        raise ValueError(f"result 必须是 pass/warning/fail/na，收到 {result}")

    inst["status"] = status
    inst["conclusion_note"] = note
    inst["measured"] = note or inst.get("measured", "")
    inst["assignee"] = assignee
    inst["finished_at"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if evidence:
        src = Path(evidence)
        if not src.exists():
            raise FileNotFoundError(f"证据文件不存在: {src}")
        ev_dir = run_dir / "evidence" / instance_id.replace("/", "_")
        ev_dir.mkdir(parents=True, exist_ok=True)
        dst = ev_dir / src.name
        shutil.copy2(src, dst)
        data = dst.read_bytes()
        inst.setdefault("evidence", []).append({
            "kind": "photo" if src.suffix.lower() in (".jpg", ".jpeg", ".png", ".heic") else "probe_log",
            "title": src.name,
            "path": str(dst.relative_to(run_dir)),
            "source": "manual-submit",
            "created_at": inst["finished_at"],
            "sha256": hashlib.sha256(data).hexdigest()[:16],
        })

    run["overall"] = recompute_overall(run["instances"])
    run["counts"] = recompute_counts(run["instances"])
    run_file.write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
    return run


def recompute_counts(instances: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {"total": len(instances)}
    for i in instances:
        counts[i["status"]] = counts.get(i["status"], 0) + 1
    return counts


def recompute_overall(instances: list[dict]) -> str:
    statuses = {i["status"] for i in instances}
    if "FAIL" in statuses:
        return CheckStatus.FAIL.value
    if "PASS_WITH_WARNING" in statuses:
        return CheckStatus.WARNING.value
    if "PENDING" in statuses or "RUNNING" in statuses:
        return CheckStatus.INCOMPLETE.value
    return CheckStatus.PASS.value
