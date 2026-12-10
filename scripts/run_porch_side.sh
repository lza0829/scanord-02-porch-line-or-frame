#!/bin/sh
# 双肩采纳侧（porch line-or-frame）合取验收：
# 两笔对不齐样本听边相反、听边对调整表对调、冷启仍认同一采纳侧、
# 消隐肩宽页与有效窗格同边、坐标校尺窗内集合同边、邻路结果不被改写。
# 纯标准库 Python，不需要 iverilog/yosys。
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/data/runs"
mkdir -p "$OUT"
cd "$ROOT"

python3 -m harness.porch_side --accept 2>&1 | tee "$OUT/porch_side.log"
grep -q "PORCH_SIDE_PASS" "$OUT/porch_side.log"
echo "PORCH_SIDE_SUITE_PASS" | tee -a "$OUT/porch_side.log"
