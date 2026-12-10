# -*- coding: utf-8 -*-
"""合取闸与各观测页数据：波形 ∧ 中途 ∧ 肩宽 ∧ 综合 ∧ 双册 ∧ 并跑 ∧ 坐标。"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import List

from harness import batch_profiles, dual_slot, porch_side, synth_parse, timing_table, wave_parse

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"


def _run(script: str) -> tuple[bool, str]:
    path = ROOT / "scripts" / script
    RUNS.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["sh", str(path)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=240,
    )
    text = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    return proc.returncode == 0, text


def catalog_view() -> dict:
    rtl = sorted((ROOT / "rtl").glob("*.v"))
    hdr = sorted((ROOT / "rtl").glob("*.vh"))
    tb = sorted((ROOT / "tb").glob("*.v"))
    fix = timing_table.catalog_rows()
    return {
        "title": "时序总册",
        "summary": f"{len(rtl)} 个模块 · {len(tb)} 套激励 · {len(fix)} 份夹具",
        "lines": [f"{p.name}（器件）" for p in rtl]
        + [f"{p.name}（激励）" for p in tb]
        + [f"{r[0]}（夹具）" for r in fix[:8]],
        "table": {
            "headers": ["夹具", "说明", "行总", "场总", "有效拍"],
            "rows": fix,
        },
        "ok": len(rtl) >= 10 and len(tb) >= 5 and len(fix) >= 18,
    }


def run_simulation() -> dict:
    ok, log = _run("run_sim.sh")
    lines = [ln for ln in log.splitlines() if ln.strip()][-16:]
    return {
        "title": "行距刻度",
        "summary": "主激励与坐标激励均通过" if ok else "行距/坐标激励未通过",
        "lines": lines or ["（无输出）"],
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["主激励", "通过" if "TB_PASS" in log else "失败"],
                ["坐标激励", "通过" if "XY_PASS" in log else "失败"],
                ["标记", wave_parse.sim_banner()],
            ],
        },
        "ok": ok,
    }


def vline_view() -> dict:
    rows = timing_table.truth_rows_vline()
    mid_ok = "MID_PASS" in (RUNS / "mid.log").read_text(encoding="utf-8", errors="replace") if (RUNS / "mid.log").exists() else False
    return {
        "title": "场距刻度",
        "summary": "场向参数与中途清场激励对照",
        "lines": [
            "场同步、场肩与有效纵窗决定帧高。",
            f"中途清场激励：{wave_parse.mid_banner()}",
        ],
        "table": {"headers": ["项", "拍数"], "rows": rows},
        "ok": bool(rows) and mid_ok,
    }


def sync_view() -> dict:
    return {
        "title": "同步脉宽",
        "summary": "行/场同步默认低有效，极性可作分叉埋面",
        "lines": [
            f"主激励标记：{wave_parse.sim_banner()}",
            "同步脉宽必须落在消隐区内，不得吞掉有效窗。",
        ],
        "table": {
            "headers": ["项", "口径"],
            "rows": [
                ["行同步", "低有效默认"],
                ["场同步", "低有效默认"],
                ["极性钩子", "已接到成形模块"],
            ],
        },
        "ok": "TB_PASS" in wave_parse.sim_banner() or wave_parse.sim_banner() == "SIM_SUITE_PASS",
    }


def run_porch() -> dict:
    ok, log = _run("run_porch.sh")
    lines = [ln for ln in log.splitlines() if ln.strip()][-12:]
    side = porch_side.current_side()
    side_ok = porch_side.gate_ok()
    rows = [
        ["装载激励", "通过" if ok else "失败"],
        ["标记", wave_parse.porch_banner()],
        ["采纳侧", f"{side}｜{porch_side.SIDE_LABELS[side]}｜政策桩 {porch_side.SIDE_POLICY[side]}"],
        ["双肩同边闸", "通过" if side_ok else "未过"],
    ]
    # 消隐肩宽页写明的采纳侧，必须与有效窗格/坐标校尺是同一条边。
    rows.extend(porch_side.porch_table_rows(side))
    return {
        "title": "消隐肩宽",
        "summary": "肩宽册可装载并读回；双肩对不齐时按写明的采纳侧记账" if ok else "肩宽装载未通过",
        "lines": lines or ["（无输出）"],
        "table": {
            "headers": ["项", "结果"],
            "rows": rows,
        },
        "ok": ok and side_ok,
        "adopt_side": side,
        "adopt_side_label": porch_side.SIDE_LABELS[side],
        "side_ledger": porch_side.panel_payload(side),
        "side_gate": porch_side.matrix_checks(),
    }


def window_view() -> dict:
    rows = timing_table.truth_rows_hline()
    xy = wave_parse.xy_banner()
    side = porch_side.current_side()
    ledger = porch_side.panel_payload(side)
    # 有效窗格的横窗拍数只认消隐肩宽页写明的同一采纳边。
    rows.extend(porch_side.window_table_rows(side))
    return {
        "title": "有效窗格",
        "summary": "有效窗由行肩与场肩夹出；双肩对不齐时横窗拍数只认采纳边"
        + f"（当前 {side}：{porch_side.SIDE_LABELS[side]}）",
        "lines": [
            f"坐标激励：{xy}",
            "窗外坐标必须归零，窗内横纵从零起算。",
            f"采纳侧：{side}（{porch_side.SIDE_LABELS[side]}）；"
            f"两笔对不齐样本当前横窗拍向量 {ledger['current_vector']}。",
        ],
        "table": {"headers": ["行向项", "拍数"], "rows": rows},
        "ok": xy == "XY_PASS" and porch_side.gate_ok(),
        "adopt_side": side,
        "adopt_side_label": porch_side.SIDE_LABELS[side],
        "side_ledger": ledger,
    }


def coords_view() -> dict:
    rows = wave_parse.scenario_rows()
    wave_ok = all(r[2] == "过" for r in rows)
    side = porch_side.current_side()
    sets = porch_side.coord_sets(side)
    # 坐标校尺窗内集合必须跟同一采纳侧：集合长度即该边承认的横窗拍数。
    for item in sets:
        rows.append(
            [
                item["code"],
                f'{item["sample"]} 窗内集合 {item["range"]}（听{("行" if side == "line" else "场")}）',
                f'{item["beats"]}拍·同边过' if item["consistent"] else "集合错位",
            ]
        )
    side_ok = porch_side.gate_ok() and all(item["consistent"] for item in sets)
    return {
        "title": "坐标校尺",
        "summary": "多套激励对拍；窗内集合与消隐肩宽页采纳侧同边" if (wave_ok and side_ok) else "仍有激励未过或听边错位",
        "lines": [
            "校尺覆盖主激励、坐标、中途清场、肩宽装载。",
            f"最近坐标标记：{wave_parse.xy_banner()}",
            f"当前采纳侧：{side}（{porch_side.SIDE_LABELS[side]}）；窗内集合按此边出账。",
        ],
        "table": {"headers": ["序号", "用例", "状态"], "rows": rows},
        "ok": wave_ok and side_ok,
        "adopt_side": side,
        "adopt_side_label": porch_side.SIDE_LABELS[side],
        "side_sets": sets,
        "side_ledger": porch_side.panel_payload(side),
    }


def run_mid() -> dict:
    ok, log = _run("run_mid.sh")
    lines = [ln for ln in log.splitlines() if ln.strip()][-10:]
    return {
        "title": "中途清场",
        "summary": "帧内清场脉冲可触发" if ok else "中途清场未通过",
        "lines": lines or ["（无输出）"],
        "table": {
            "headers": ["项", "结果"],
            "rows": [["清场激励", "通过" if ok else "失败"]],
        },
        "ok": ok,
    }


def run_synth() -> dict:
    ok, log = _run("run_synth.sh")
    status = synth_parse.synth_status()
    latch_hit = synth_parse.latch_hit(log) if log else status["latch_hit"]
    ok = ok and (not latch_hit) and ("SYNTH_PASS" in log)
    lines = [ln for ln in log.splitlines() if ln.strip()][-12:] or status["lines"]
    return {
        "title": "综合净室",
        "summary": "未发现锁存器痕迹" if ok else "综合净室未通过",
        "lines": lines or ["（无输出）"],
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["综合脚本", "通过" if ok else "失败"],
                ["锁存器痕迹", "有" if latch_hit else "无"],
            ],
        },
        "ok": ok,
    }


def guide_view() -> dict:
    return {
        "title": "使用须知",
        "summary": "通关总页与行场、综合、邻签须同时可核对",
        "lines": [
            "本仓是扫描线时序发生器，不是同步队列，也不是温度格网。",
            "页面只展示摘要、条目和表格，不展示原始结构包。",
            "合取要求：波形、中途、肩宽、坐标、综合、双册、邻签禁串、并跑同时过。",
            "不要做成游戏渲染器或 Canvas 画布。",
        ],
        "table": {
            "headers": ["只做一半", "后果"],
            "rows": [
                ["只仿真", "可能漏掉锁存器"],
                ["只综合", "可能漏掉坐标对拍"],
                ["不看双册/邻签", "听甲听乙与禁串无法核"],
            ],
        },
        "ok": True,
    }


def run_neighbor() -> dict:
    ok, log = _run("run_neighbor.sh")
    hooks_ok, hooks_log = _run("run_hooks.sh")
    lines = [ln for ln in (log + "\n" + hooks_log).splitlines() if ln.strip()][-16:]
    return {
        "title": "邻签禁串",
        "summary": "双线程邻签与双核激励均过" if (ok and hooks_ok) else "邻签或双核激励未过",
        "lines": lines or ["（无输出）"],
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["双线程邻签", "通过" if ok else "失败"],
                ["双核激励", "通过" if hooks_ok else "失败"],
            ],
        },
        "ok": ok and hooks_ok,
    }


def run_suite() -> dict:
    sim = run_simulation()
    mid = run_mid()
    porch = run_porch()
    syn = run_synth()
    dual = dual_slot.dual_view()
    neighbor = run_neighbor()
    batch = batch_profiles.batch_view()
    coords = coords_view()
    side = porch_side.current_side()
    side_gate_ok = porch_side.gate_ok()
    parts: List[str] = [
        f"行距/坐标：{'过' if sim['ok'] else '否'}",
        f"中途清场：{'过' if mid['ok'] else '否'}",
        f"消隐肩宽：{'过' if porch['ok'] else '否'}",
        f"综合净室：{'过' if syn['ok'] else '否'}",
        f"双册对读：{'过' if dual['ok'] else '否'}",
        f"邻签禁串：{'过' if neighbor['ok'] else '否'}",
        f"并跑时序：{'过' if batch['ok'] else '否'}",
        f"坐标校尺：{'过' if coords['ok'] else '否'}",
        porch_side.suite_part(side),
    ]
    ok = all(
        [
            sim["ok"],
            mid["ok"],
            porch["ok"],
            syn["ok"],
            dual["ok"],
            neighbor["ok"],
            batch["ok"],
            coords["ok"],
            side_gate_ok,
        ]
    )
    side_block = porch_side.suite_report_block(side)
    report = (
        "通关总页\n"
        + "\n".join(parts + side_block)
        + ("\n总评：通过" if ok else "\n总评：未通过")
    )
    (RUNS / "conj.txt").write_text("CONJ_PASS\n" if ok else "CONJ_FAIL\n", encoding="utf-8")
    # 刷新双肩矩阵人读表，供冷启后外部核对通关灯所认的采纳侧。
    porch_side.write_table_artifact(side)
    return {
        "title": "通关总页",
        "summary": "全部通过" if ok else "未全部通过",
        "lines": parts + side_block,
        "report": report,
        "table": {
            "headers": ["门禁", "结果"],
            "rows": [[a.split("：")[0], a.split("：", 1)[1]] for a in parts],
        },
        "ok": ok,
        "adopt_side": side,
        "adopt_side_label": porch_side.SIDE_LABELS[side],
        "side_gate": porch_side.matrix_checks(),
    }
