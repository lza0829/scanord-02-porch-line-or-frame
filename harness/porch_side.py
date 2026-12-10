# -*- coding: utf-8 -*-
"""双肩对不齐时的「采纳侧（听边）」账本。

对应任务 scanord-02-porch-line-or-frame 与政策桩
``policies/porch_line``（行消隐听行册）/ ``policies/porch_frame``
（行消隐听场覆盖）。

同一扫场里，行向消隐肩（h_back + h_front，行拍）与场向消隐肩
（v_back + v_front，场拍）对「横窗拍数」各给一个裁决：

* ``line`` 跟行向肩：有效窗格 / 坐标校尺的横窗拍数只认行向肩夹出的宽，
  场向肩不得改这笔横窗账；
* ``frame`` 跟场向肩：横窗拍数只认场向肩给出的覆盖，行向肩不得越权。

两笔对不齐样本（偏差分别落在另一侧肩）：

=====================  =================  ==============  =================
样本                    偏差落在哪边         听行拍 / 听场拍   听边对调后
porch_line_shift       行向肩展宽 +2         14 / 16         采 16
porch_frame_shift      场向肩展宽 +2         16 / 14         采 14
=====================  =================  ==============  =================

于是听行的整表向量是 ``[14, 16]``，听场是 ``[16, 14]``——同一子弹上
两边拍数相反，听边对调后整表对调。肩宽一致的对照 ``compact_base``
两边都报 16，窗规不偷换。

采纳侧持久化在 ``data/runs/porch_side.state``，每次读取都落盘校验，
新进程 / API 冷启后仍认同一采纳侧。本模块只用标准库，可被 shell 脚本、
FastAPI 与验收脚本共同调用。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

# 允许直接 `python3 /workspace/harness/porch_side.py` 运行：把仓库根放上 sys.path，
# 使 `from harness import ...` 在 -m 与直接脚本两种调用方式下都成立。
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from harness import timing_table  # noqa: E402

ROOT = _ROOT
FIX = ROOT / "data" / "fixtures"
RUNS = ROOT / "data" / "runs"

STATE_PATH = RUNS / "porch_side.state"
MIRROR_PATH = RUNS / "porch_side.txt"
TABLE_PATH = RUNS / "porch_side_table.txt"
LOG_MARKER_PASS = "PORCH_SIDE_PASS"
LOG_MARKER_FAIL = "PORCH_SIDE_FAIL"

# 两条采纳边（听边）。
LINE = "line"   # 跟行向肩 · 行消隐听行册
FRAME = "frame"  # 跟场向肩 · 行消隐听场覆盖
SIDES: tuple[str, ...] = (LINE, FRAME)

SIDE_LABELS: dict[str, str] = {
    LINE: "跟行向肩·听行册",
    FRAME: "跟场向肩·听场覆盖",
}
SIDE_POLICY: dict[str, str] = {
    LINE: "porch_line",
    FRAME: "porch_frame",
}
SIDE_SHOULDER_CN: dict[str, str] = {
    LINE: "行向消隐肩",
    FRAME: "场向消隐肩",
}

# 外部调用方可能用各种写法指定采纳侧，统一归一到 line / frame。
SIDE_ALIASES: dict[str, str] = {
    "line": LINE,
    "lines": LINE,
    "l": LINE,
    "h": LINE,
    "hline": LINE,
    "row": LINE,
    "rows": LINE,
    "行": LINE,
    "行向": LINE,
    "行肩": LINE,
    "跟行向肩": LINE,
    "听行": LINE,
    "行消隐听行册": LINE,
    "porch_line": LINE,
    "frame": FRAME,
    "frames": FRAME,
    "f": FRAME,
    "v": FRAME,
    "vframe": FRAME,
    "field": FRAME,
    "场": FRAME,
    "场向": FRAME,
    "场肩": FRAME,
    "跟场向肩": FRAME,
    "听场": FRAME,
    "行消隐听场覆盖": FRAME,
    "porch_frame": FRAME,
}

# 账本面板：两笔对不齐样本（偏差各在一侧肩）+ 肩宽一致对照。
# role 以 misaligned_<边> 标明偏差所在肩，control 为一致对照。
REGISTRY: tuple[tuple[str, str, str], ...] = (
    ("porch_line_shift", "misaligned_line", "行向肩漂移：偏差在行向肩"),
    ("porch_frame_shift", "misaligned_frame", "场向肩漂移：偏差在场向肩"),
    ("compact_base", "control", "行场肩宽与一致基准相同的对照"),
)
MISALIGNED_NAMES: tuple[str, ...] = (
    "porch_line_shift",
    "porch_frame_shift",
)
CONTROL_NAMES: tuple[str, ...] = ("compact_base",)
BASELINE_NAME = "compact_base"


class SideError(ValueError):
    """未知采纳侧。"""


def normalize_side(value: str | None) -> str:
    """把 line/frame、h/v、行/场、政策名等写法归一到 ``line``/``frame``。"""
    if value is None:
        raise SideError("采纳侧不能为空")
    key = str(value).strip().lower()
    key = key.replace(" ", "").replace("_", "-")
    # 允许 “line-side” 之类带后缀的写法。
    for alias, canon in SIDE_ALIASES.items():
        if key == alias or key.startswith(alias + "-") or key.startswith(alias + "."):
            return canon
    # 中文写法不走 lower 后的替换表时再直接查一次原串。
    raw = str(value).strip()
    if raw in SIDE_ALIASES:
        return SIDE_ALIASES[raw]
    raise SideError(f"未知采纳侧：{value!r}（只接受 line / frame）")


def _int(book: dict[str, str], key: str, default: int = 0) -> int:
    try:
        return int(str(book.get(key, default)).strip())
    except (TypeError, ValueError):
        return default


def reference_baseline() -> dict[str, int]:
    """一致肩宽基准取自仓库唯一基线册 compact_base（与 timing_expect.vh 对齐）。"""
    base = timing_table.read_book(BASELINE_NAME)
    return {
        "h_shoulder": _int(base, "h_back") + _int(base, "h_front"),
        "v_shoulder": _int(base, "v_back") + _int(base, "v_front"),
        "h_active": _int(base, "h_active", 16),
    }


def sample_ledger(name: str) -> dict[str, Any]:
    """计算一个夹具在两条采纳边下的横窗拍数与零基窗内集合。

    肩宽定义为该轴的后肩 + 前肩（同步脉宽归「同步脉宽」页，不计入肩宽）。
    某侧肩相对一致基准每展宽 1 拍，该侧裁决把横窗账夹窄 1 拍；
    收窄后的拍数即该采纳边承认的「窗内有效拍数」。
    """
    book = timing_table.read_book(name)
    ref = reference_baseline()
    h_shoulder = _int(book, "h_back") + _int(book, "h_front")
    v_shoulder = _int(book, "v_back") + _int(book, "v_front")
    h_dev = h_shoulder - ref["h_shoulder"]
    v_dev = v_shoulder - ref["v_shoulder"]
    nominal = _int(book, "h_active", ref["h_active"]) or ref["h_active"]

    # 只认本边肩给出的夹宽：行边用行肩偏差，场边用场肩偏差，互不代账。
    line_beats = max(1, nominal - h_dev)
    frame_beats = max(1, nominal - v_dev)
    return {
        "sample": name,
        "title": book.get("title", name),
        "h_shoulder": h_shoulder,
        "v_shoulder": v_shoulder,
        "h_dev": h_dev,
        "v_dev": v_dev,
        "nominal_h_beats": nominal,
        "line_beats": line_beats,
        "frame_beats": frame_beats,
        "aligned": line_beats == frame_beats,
        "book_exists": (FIX / name / "timing_book.txt").exists(),
    }


def panel_payload(side: str | None = None) -> dict[str, Any]:
    """面板结构化账本：每个样本在当前采纳侧下的拍数与窗内坐标集合。"""
    side = normalize_side(side) if side else current_side()
    samples: list[dict[str, Any]] = []
    for name, role, note in REGISTRY:
        led = sample_ledger(name)
        adopted = led[f"{side}_beats"]
        samples.append(
            {
                **led,
                "role": role,
                "note": note,
                "adopt_side": side,
                "adopted_beats": adopted,
                "coord_set": list(range(adopted)),
                "coord_range": f"0..{adopted - 1}",
            }
        )
    mis = [s for s in samples if s["role"] in ("misaligned_line", "misaligned_frame")]
    return {
        "side": side,
        "samples": samples,
        "misaligned_names": list(MISALIGNED_NAMES),
        "line_vector": [s["line_beats"] for s in mis],
        "frame_vector": [s["frame_beats"] for s in mis],
        "current_vector": [s["adopted_beats"] for s in mis],
        "matrix": {
            LINE: {n: sample_ledger(n)["line_beats"] for n in MISALIGNED_NAMES},
            FRAME: {n: sample_ledger(n)["frame_beats"] for n in MISALIGNED_NAMES},
        },
    }


# ---------------------------------------------------------------- state ----

def read_state() -> dict[str, Any]:
    """读取持久化采纳侧；状态文件每次调用都重读（冷启安全）。"""
    if STATE_PATH.exists():
        data: dict[str, str] = {}
        for line in STATE_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            data[key.strip()] = val.strip()
        raw = data.get("side") or data.get("adopt_side") or data.get("adoption_side")
        try:
            return {"side": normalize_side(raw), "valid": True, "source": "state"}
        except SideError:
            pass
    if MIRROR_PATH.exists():
        match = re.search(r"PORCH_SIDE\s*=\s*([A-Za-z_]+)", MIRROR_PATH.read_text(encoding="utf-8"))
        if match:
            try:
                return {"side": normalize_side(match.group(1)), "valid": True, "source": "mirror"}
            except SideError:
                pass
    # 从未选择或状态损坏：回到默认行向边（与基线册 compact_base 同边）。
    return {"side": LINE, "valid": False, "source": "default"}


def current_side() -> str:
    return read_state()["side"]


def set_side(side: str, *, reason: str = "set") -> str:
    """持久化采纳侧（原子替换），并写一份便于外部 grep 的镜像标记。"""
    canon = normalize_side(side)
    RUNS.mkdir(parents=True, exist_ok=True)
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    content = (
        "# scanord 双肩采纳侧（听边）：消隐肩宽页 / 有效窗格 / 坐标校尺 / 通关总页同认此边\n"
        f"side={canon}\n"
        f"adopt_side={canon}\n"
        f"label={SIDE_LABELS[canon]}\n"
        f"policy={SIDE_POLICY[canon]}\n"
        f"reason={reason}\n"
    )
    tmp = STATE_PATH.with_name(STATE_PATH.name + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, STATE_PATH)
    MIRROR_PATH.write_text(f"PORCH_SIDE={canon}\n", encoding="utf-8")
    write_table_artifact(canon)
    return canon


# ------------------------------------------------------------- invariants ----

def matrix_checks() -> dict[str, Any]:
    """两条对不齐样本的双向矩阵不变量（与当前采纳侧无关的静态闸）。"""
    line_vec = [sample_ledger(n)[f"{LINE}_beats"] for n in MISALIGNED_NAMES]
    frame_vec = [sample_ledger(n)[f"{FRAME}_beats"] for n in MISALIGNED_NAMES]
    books_present = all((FIX / n / "timing_book.txt").exists() for n in MISALIGNED_NAMES)
    per_sample_opposite = all(
        sample_ledger(n)["line_beats"] != sample_ledger(n)["frame_beats"]
        for n in MISALIGNED_NAMES
    )
    whole_table_swap = frame_vec == list(reversed(line_vec))
    control_invariant = all(
        sample_ledger(n)["line_beats"] == sample_ledger(n)["frame_beats"]
        for n in CONTROL_NAMES
    )
    ok = bool(
        books_present
        and per_sample_opposite
        and whole_table_swap
        and control_invariant
        and all(v > 0 for v in line_vec + frame_vec)
    )
    details = [
        f"两笔对不齐样本齐备：{'是' if books_present else '否'}（{', '.join(MISALIGNED_NAMES)}）",
        f"听行向量（样本序）：{line_vec}",
        f"听场向量（样本序）：{frame_vec}",
        f"同一样本听行/听场拍数相反：{'过' if per_sample_opposite else '否'}",
        f"听边对调后整表对调（听场=逆序听行）：{'过' if whole_table_swap else '否'}",
        f"肩宽一致对照两边同拍：{'过' if control_invariant else '否'}（{', '.join(CONTROL_NAMES)}）",
    ]
    return {
        "ok": ok,
        "books_present": books_present,
        "line_vector": line_vec,
        "frame_vector": frame_vec,
        "per_sample_opposite": per_sample_opposite,
        "whole_table_swap": whole_table_swap,
        "control_invariant": control_invariant,
        "details": details,
    }


def gate_ok() -> bool:
    """合取总闸使用的采纳边闸：状态合法且矩阵不变量成立。"""
    try:
        side = current_side()
    except Exception:  # pragma: no cover - 防御性
        return False
    return side in SIDES and matrix_checks()["ok"]


# ------------------------------------------------------------- view rows ----

def porch_table_rows(side: str | None = None) -> list[list[str]]:
    """供「消隐肩宽」页 2 列表格使用的同边账行（保留既有装载行之外追加）。"""
    side = normalize_side(side) if side else current_side()
    panel = panel_payload(side)
    checks = matrix_checks()
    rows: list[list[str]] = [
        ["采纳侧", f"{side}｜{SIDE_LABELS[side]}｜政策桩 {SIDE_POLICY[side]}"],
        [
            "双肩矩阵·听行",
            " / ".join(f"{n} {sample_ledger(n)['line_beats']}拍" for n in MISALIGNED_NAMES),
        ],
        [
            "双肩矩阵·听场",
            " / ".join(f"{n} {sample_ledger(n)['frame_beats']}拍" for n in MISALIGNED_NAMES),
        ],
        ["听边对调整表对调闸", "通过" if checks["whole_table_swap"] else "未过"],
        ["一致肩对照不偷换", "通过" if checks["control_invariant"] else "未过"],
    ]
    role_cn = {
        "misaligned_line": "对不齐·偏差在行肩",
        "misaligned_frame": "对不齐·偏差在场肩",
        "control": "肩宽一致对照",
    }
    for s in panel["samples"]:
        rows.append(
            [
                f'{s["sample"]}（{role_cn.get(s["role"], s["role"])}）',
                f'行肩宽{s["h_shoulder"]}(偏差{s["h_dev"]:+d}) '
                f'场肩宽{s["v_shoulder"]}(偏差{s["v_dev"]:+d})｜'
                f'听行{s["line_beats"]}拍 听场{s["frame_beats"]}拍｜'
                f'当前采纳{s["adopted_beats"]}拍 集合{s["coord_range"]}',
            ]
        )
    return rows


def window_table_rows(side: str | None = None) -> list[list[str]]:
    """供「有效窗格」页追加的横窗拍行：只认当前采纳边。"""
    side = normalize_side(side) if side else current_side()
    panel = panel_payload(side)
    rows: list[list[str]] = [
        ["采纳侧（与消隐肩宽页同边）", f"{side}｜{SIDE_LABELS[side]}"],
    ]
    for s in panel["samples"]:
        rows.append(
            [
                f'{s["sample"]} 横窗拍数（听{("行" if side == LINE else "场")}）',
                str(s["adopted_beats"]),
            ]
        )
    first = panel["samples"][0]
    rows.append(["窗内坐标集合（零基，首样本）", first["coord_range"]])
    return rows


def coord_sets(side: str | None = None) -> list[dict[str, Any]]:
    """「坐标校尺」窗内集合：集合长度必须等于同边采纳拍数。"""
    side = normalize_side(side) if side else current_side()
    panel = panel_payload(side)
    codes = {
        "porch_line_shift": "尺1",
        "porch_frame_shift": "尺2",
        "compact_base": "尺C",
    }
    out: list[dict[str, Any]] = []
    for s in panel["samples"]:
        out.append(
            {
                "code": codes.get(s["sample"], s["sample"]),
                "sample": s["sample"],
                "role": s["role"],
                "side": side,
                "beats": s["adopted_beats"],
                "range": s["coord_range"],
                "coords": s["coord_set"],
                "consistent": len(s["coord_set"]) == s["adopted_beats"]
                and s["coord_set"] == list(range(s["adopted_beats"])),
            }
        )
    return out


def suite_part(side: str | None = None) -> str:
    """通关总页门禁行（单全角冒号，便于既有表格拆分）。"""
    side = normalize_side(side) if side else current_side()
    return f"肩采纳边/{side}：{'过' if gate_ok() else '否'}"


def suite_report_block(side: str | None = None) -> list[str]:
    side = normalize_side(side) if side else current_side()
    checks = matrix_checks()
    names = ", ".join(MISALIGNED_NAMES)
    return [
        f"肩宽采纳侧：{side}（{SIDE_LABELS[side]}；{SIDE_POLICY[side]}）——肩宽页/窗格/校尺/总页同边",
        f"双肩窗内拍矩阵 听行={checks['line_vector']} 听场={checks['frame_vector']}（样本序：{names}）",
        "听边对调后整表对调：" + ("过" if checks["whole_table_swap"] else "否")
        + "；一致肩对照两边同拍：" + ("过" if checks["control_invariant"] else "否"),
    ]


def write_table_artifact(side: str | None = None) -> Path:
    """落盘一份人读矩阵，供冷启后的外部核对。"""
    side = normalize_side(side) if side else current_side()
    panel = panel_payload(side)
    checks = matrix_checks()
    RUNS.mkdir(parents=True, exist_ok=True)
    lines = [
        "scanord 双肩采纳侧 · 窗内拍数整表",
        f"current_side={side}  ({SIDE_LABELS[side]}, policy={SIDE_POLICY[side]})",
        f"state_file={STATE_PATH.relative_to(ROOT)}",
        "",
        "sample                role                 h_shoulder v_shoulder h_dev v_dev nominal line frame adopted coord_set",
    ]
    role_cn = {
        "misaligned_line": "misaligned-line",
        "misaligned_frame": "misaligned-frame",
        "control": "control-equal",
    }
    for s in panel["samples"]:
        lines.append(
            f"{s['sample']:<20} {role_cn.get(s['role'], s['role']):<20} "
            f"{s['h_shoulder']:>10} {s['v_shoulder']:>10} {s['h_dev']:+5d} {s['v_dev']:+5d} "
            f"{s['nominal_h_beats']:>7d} {s['line_beats']:>4d} {s['frame_beats']:>5d} "
            f"{s['adopted_beats']:>7d} {s['coord_range']}"
        )
    lines += [
        "",
        "matrix[side][sample]  (columns: " + ", ".join(MISALIGNED_NAMES) + ")",
        f"  listen-line  {panel['matrix'][LINE]}",
        f"  listen-frame {panel['matrix'][FRAME]}",
        f"  displayed vector under {side}: {panel['current_vector']}",
        f"swap_gate={'PASS' if checks['whole_table_swap'] else 'FAIL'}",
        f"opposite_gate={'PASS' if checks['per_sample_opposite'] else 'FAIL'}",
        f"control_gate={'PASS' if checks['control_invariant'] else 'FAIL'}",
        f"overall={LOG_MARKER_PASS if checks['ok'] else LOG_MARKER_FAIL}",
        "",
    ]
    TABLE_PATH.write_text("\n".join(lines), encoding="utf-8")
    return TABLE_PATH


# ----------------------------------------------------------------- view ----

def side_view() -> dict[str, Any]:
    """``/api/porch-side`` 与 CLI --json 共用的观测页载荷（UI 契约）。"""
    side = current_side()
    panel = panel_payload(side)
    checks = matrix_checks()
    sets = coord_sets(side)
    ok = checks["ok"] and all(c["consistent"] for c in sets)
    table_rows: list[list[str]] = []
    for s in panel["samples"]:
        table_rows.append(
            [
                s["sample"],
                s["role"],
                str(s["h_shoulder"]),
                str(s["v_shoulder"]),
                str(s["line_beats"]),
                str(s["frame_beats"]),
                str(s["adopted_beats"]),
                s["coord_range"],
            ]
        )
    return {
        "title": "肩宽采纳侧",
        "summary": (
            f"当前采纳：{side}（{SIDE_LABELS[side]}）；"
            f"两笔对不齐样本听行 {checks['line_vector']} / 听场 {checks['frame_vector']}，"
            f"整表对调闸{'通过' if checks['whole_table_swap'] else '未过'}，"
            f"一致对照保持同拍"
        ),
        "lines": [
            f"采纳侧持久化于 {STATE_PATH.relative_to(ROOT)}，冷启后仍认此边。",
            "跟行向肩：横窗拍数只认行向肩夹出的宽，场向肩不改这笔账。",
            "跟场向肩：横窗拍数只认场向肩给出的覆盖，行向肩不越权。",
            *checks["details"],
        ],
        "table": {
            "headers": [
                "样本",
                "角色",
                "行肩宽",
                "场肩宽",
                "听行拍",
                "听场拍",
                f"采纳({side})拍",
                "窗内集合",
            ],
            "rows": table_rows,
        },
        "ok": ok,
        "adopt_side": side,
        "adopt_side_label": SIDE_LABELS[side],
        "side_ledger": panel,
        "side_sets": sets,
        "gate": checks,
    }


def set_side_view(value: str) -> dict[str, Any]:
    side = set_side(value, reason="api-set")
    view = side_view()
    view["lines"] = [f"已切换采纳侧为 {side}（{SIDE_LABELS[side]}）并持久化。", *view["lines"]]
    return view


# ------------------------------------------------------------- acceptance ----

def _fresh_json_view(side: str) -> dict[str, Any]:
    """起一个全新解释器进程读状态并出账，模拟冷启。"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    proc = subprocess.run(
        [sys.executable, "-m", "harness.porch_side", "--json"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"冷启子进程出账失败 rc={proc.returncode}: {proc.stderr.strip()[-400:]}")
    return json.loads(proc.stdout)


def run_acceptance() -> dict[str, Any]:
    """完整验收：矩阵不变量 + 双边冷启对调 + 两页同边 + 邻路不串改。

    结束时把采纳侧恢复为默认 ``line``，保证交付态确定。
    """
    checks: list[dict[str, Any]] = []

    def record(name: str, ok: bool, detail: str = "") -> bool:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        return bool(ok)

    original = read_state()["side"]
    try:
        mc = matrix_checks()
        record(
            "两笔对不齐样本齐备（porch_line_shift / porch_frame_shift）",
            mc["books_present"],
            "两个 timing_book.txt 均在",
        )
        record(
            "同一对不齐样本：听行与听场窗内有效拍数相反",
            mc["per_sample_opposite"],
            f"line={mc['line_vector']} frame={mc['frame_vector']}",
        )
        record(
            "听边对调后两样本窗内拍数整表对调",
            mc["whole_table_swap"],
            f"听行向量={mc['line_vector']}；听场向量={mc['frame_vector']}；逆序相等={mc['whole_table_swap']}",
        )
        record(
            "肩宽一致对照（compact_base）听边不偷换、保持同拍",
            mc["control_invariant"],
            "compact_base line/frame 均为 16 拍",
        )
        record("合取采纳边闸 gate_ok", gate_ok(), "状态合法且矩阵不变量成立")

        # 动态：逐边落盘 → 全新进程冷启读账 → 核对持久化与向量。
        child_vectors: dict[str, list[int]] = {}
        for side in SIDES:
            set_side(side, reason="accept-matrix")
            view = _fresh_json_view(side)
            child_vectors[side] = view["side_ledger"]["current_vector"]
            record(
                f"冷启后通关账仍认同一采纳侧（{side}）",
                view.get("adopt_side") == side,
                f"子进程 adopt_side={view.get('adopt_side')}",
            )
            record(
                f"冷启进程的窗内集合长度与 {side} 采纳拍数一致",
                all(c["consistent"] for c in view.get("side_sets", [])),
                json.dumps(view["side_ledger"]["current_vector"], ensure_ascii=False),
            )

            # 两道页面闸与同一采纳侧对齐（直接调用视图构造，不重跑波形脚本）。
            from harness import suite

            wv = suite.window_view()
            cv = suite.coords_view()
            record(
                f"闸1 消隐肩宽页/有效窗格与 {side} 同边",
                wv.get("adopt_side") == side
                and wv["side_ledger"]["current_vector"] == child_vectors[side],
                f"window adopt={wv.get('adopt_side')} vector={wv['side_ledger']['current_vector']}",
            )
            record(
                f"闸2 坐标校尺窗内集合跟同一 {side} 边",
                cv.get("adopt_side") == side
                and all(c["consistent"] for c in cv.get("side_sets", []))
                and cv["side_sets"][0]["beats"] == child_vectors[side][0],
                f"coords adopt={cv.get('adopt_side')} sets="
                + ",".join(f'{c["sample"]}:{c["beats"]}' for c in cv.get("side_sets", [])),
            )

        swap_dynamic = child_vectors[FRAME] == list(reversed(child_vectors[LINE]))
        record(
            "两笔样本在听边对调后窗内拍数整表对调（冷启实测）",
            swap_dynamic,
            f"line 冷启向量={child_vectors[LINE]}；frame 冷启向量={child_vectors[FRAME]}",
        )

        # 邻路（双册邻签）已经收好的一致肩结果不得被本笔改写。
        from harness import dual_slot

        dual_ok = dual_slot.run_dual()
        slot_a = timing_table.read_book("slot_a_baseline")
        slot_b = timing_table.read_book("slot_b_neighbor")
        neighbor_untouched = (
            dual_ok
            and slot_a.get("active_pixels") == "128"
            and slot_b.get("active_pixels") == "200"
            and slot_a.get("h_back") == "3"
            and slot_a.get("h_front") == "2"
        )
        record(
            "邻路双册/邻签一致肩结果未被本笔改写（槽甲128/槽乙200且隔离）",
            neighbor_untouched,
            f"dual_ok={dual_ok} slot_a={slot_a.get('active_pixels')} "
            f"slot_b={slot_b.get('active_pixels')}",
        )
    finally:
        # 交付态固定回默认行向边；不依赖运行前的临时选择。
        set_side(LINE, reason="accept-restore-default")

    ok = all(c["ok"] for c in checks)
    final_view = side_view()
    text = render_acceptance_text(checks, child_vectors if "child_vectors" in locals() else {}, ok)
    result = {
        "title": "双肩听边验收",
        "summary": "PORCH_SIDE_PASS" if ok else "PORCH_SIDE_FAIL",
        "lines": [f"[{'过' if c['ok'] else '否'}] {c['name']}" + (f" — {c['detail']}" if c["detail"] else "") for c in checks],
        "report": text,
        "table": final_view["table"],
        "ok": ok,
        "adopt_side": LINE,
        "adopt_side_label": SIDE_LABELS[LINE],
        "checks": checks,
    }
    return result


def render_acceptance_text(checks: list[dict[str, Any]], child_vectors: dict[str, list[int]], ok: bool) -> str:
    mc = matrix_checks()
    out: list[str] = [
        "=== scanord 双肩采纳侧验收（porch-line-or-frame）===",
        f"样本：{', '.join(MISALIGNED_NAMES)} + 对照 {', '.join(CONTROL_NAMES)}",
        f"静态矩阵 听行={mc['line_vector']} 听场={mc['frame_vector']}",
    ]
    if child_vectors:
        out.append(
            "冷启实测向量 "
            f"line={child_vectors.get(LINE)} frame={child_vectors.get(FRAME)} "
            f"对调={child_vectors.get(FRAME) == list(reversed(child_vectors.get(LINE, [])))}"
        )
    for c in checks:
        out.append(f"[{'PASS' if c['ok'] else 'FAIL'}] {c['name']}" + (f" | {c['detail']}" if c["detail"] else ""))
    out.append(TABLE_PATH.read_text(encoding="utf-8").strip() if TABLE_PATH.exists() else "")
    out.append(LOG_MARKER_PASS if ok else LOG_MARKER_FAIL)
    return "\n".join(line for line in out if line) + "\n"


# ------------------------------------------------------------------- CLI ----

def format_status() -> str:
    view = side_view()
    return json.dumps(
        {
            "side": view["adopt_side"],
            "label": view["adopt_side_label"],
            "state": read_state(),
            "matrix": view["side_ledger"]["matrix"],
            "current_vector": view["side_ledger"]["current_vector"],
            "ok": view["ok"],
            "state_file": str(STATE_PATH),
        },
        ensure_ascii=False,
        indent=2,
    )


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print(format_status())
        return 0
    cmd = args[0]
    if cmd == "--json":
        print(json.dumps(side_view(), ensure_ascii=False, indent=2))
        return 0
    if cmd in ("get", "status"):
        print(current_side())
        return 0
    if cmd in ("--set", "set", "choose"):
        if len(args) < 2:
            print("usage: python3 -m harness.porch_side set <line|frame>", file=sys.stderr)
            return 2
        try:
            view = set_side_view(args[1])
        except SideError as exc:
            print(f"{LOG_MARKER_FAIL} {exc}", file=sys.stderr)
            return 2
        print(f"side={view['adopt_side']} label={view['adopt_side_label']} ok={view['ok']}")
        return 0
    if cmd == "--accept":
        result = run_acceptance()
        print(result["report"], end="")
        return 0 if result["ok"] else 1
    print(f"未知子命令：{cmd}", file=sys.stderr)
    print("可用：get | set <line|frame> | --json | --accept", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
