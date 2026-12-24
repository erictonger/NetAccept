#!/usr/bin/env bash
# NetAccept 一键离线演示：对三个示例站点生成计划、模拟执行、出报告，并做历史回放。
# 用法：bash scripts/demo.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PYTHONPATH="${ROOT}/src:${PYTHONPATH:-}"
OUT="${ROOT}/acceptance-runs/demo"
mkdir -p "$OUT"

run_site() {
  local code="$1" profile="$2" expected="$3"
  echo "============================================================"
  echo "▶ 站点 ${code}：计划 + 模拟执行 + 报告"
  echo "============================================================"
  python3 -m netaccept run -p "examples/sites/${profile}" \
      -o "${OUT}/${code}" --demo
  echo
  echo "▶ 站点 ${code}：历史反向回放"
  python3 -m netaccept replay -p "examples/sites/${profile}" \
      -e "examples/replay/${expected}" || true
  echo
}

python3 -m netaccept stats

run_site "a01-standard"       "site-a01-standard.yaml"       "expected-standard.txt"
run_site "b02-cross-border"  "site-b02-cross-border.yaml"  "expected-cross-border.txt"
run_site "c03-lightweight"   "site-c03-lightweight.yaml"   "expected-lightweight.txt"

echo "全部演示完成，报告位于：${OUT}"
