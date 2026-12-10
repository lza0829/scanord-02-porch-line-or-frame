"""
场序控制面：只回 title/summary/lines/table/report/ok，禁止把原始结构包甩给页面。
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from harness import dual_slot, porch_side, suite

app = FastAPI(title="场序", version="0.3.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# 双肩采纳侧账本需要透传给观测页的结构化字段（仍不是原始结构包）。
_UI_EXTRA_KEYS = (
    "adopt_side",
    "adopt_side_label",
    "side_ledger",
    "side_sets",
    "side_gate",
    "gate",
    "checks",
)


def ui_only(payload: dict) -> dict:
    out: dict[str, Any] = {
        "title": payload.get("title") or "",
        "summary": payload.get("summary") or "",
        "lines": list(payload.get("lines") or []),
    }
    if payload.get("table") is not None:
        out["table"] = payload["table"]
    if payload.get("report"):
        out["report"] = payload["report"]
    if "ok" in payload:
        out["ok"] = bool(payload["ok"])
    for key in _UI_EXTRA_KEYS:
        if key in payload:
            out[key] = payload[key]
    return out


class SideBody(BaseModel):
    side: str


@app.get("/api/health")
def health():
    return ui_only(
        {
            "title": "健康",
            "summary": "场序控制面可用",
            "lines": ["扫描线时序观测就绪"],
            "ok": True,
        }
    )


@app.get("/api/catalog")
def api_catalog():
    return ui_only(suite.catalog_view())


@app.post("/api/hline")
def api_hline():
    return ui_only(suite.run_simulation())


@app.get("/api/vline")
def api_vline():
    return ui_only(suite.vline_view())


@app.get("/api/sync")
def api_sync():
    return ui_only(suite.sync_view())


@app.post("/api/porch")
def api_porch():
    return ui_only(suite.run_porch())


@app.get("/api/porch-side")
def api_porch_side_get():
    """双肩采纳侧（听边）当前值与整表账本；每次读盘，冷启安全。"""
    return ui_only(porch_side.side_view())


@app.post("/api/porch-side")
def api_porch_side_set(body: SideBody):
    """切换采纳侧：{"side": "line"} 或 {"side": "frame"}（也接受 h/v、行/场等别名）。"""
    try:
        return ui_only(porch_side.set_side_view(body.side))
    except porch_side.SideError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/porch-side/accept")
def api_porch_side_accept():
    """跑完整双肩对调验收（双边冷启子进程 + 两页同边 + 邻路回归），结束恢复默认边。"""
    result = porch_side.run_acceptance()
    return ui_only(result)


@app.post("/api/porch-side/{side}")
def api_porch_side_path(side: str):
    """路径式切换，方便 curl / 外部验收：POST /api/porch-side/frame。"""
    try:
        return ui_only(porch_side.set_side_view(side))
    except porch_side.SideError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/window")
def api_window():
    return ui_only(suite.window_view())


@app.get("/api/coords")
def api_coords():
    return ui_only(suite.coords_view())


@app.post("/api/mid")
def api_mid():
    return ui_only(suite.run_mid())


@app.post("/api/synth")
def api_synth():
    return ui_only(suite.run_synth())


@app.get("/api/dual")
def api_dual():
    return ui_only(dual_slot.dual_view())


@app.post("/api/neighbor")
def api_neighbor():
    return ui_only(suite.run_neighbor())


@app.post("/api/suite")
def api_suite():
    return ui_only(suite.run_suite())


@app.get("/api/guide")
def api_guide():
    return ui_only(suite.guide_view())
