# 场序 scanord

扫描线时序控制器（行/场同步 · 消隐 · 有效像素窗）。

合取：波形仿真过 ∧ 中途清场 ∧ 肩宽装载 ∧ 双肩听边同边 ∧ 综合无锁存 ∧ 双册对读 ∧ 并跑区分 ∧ 坐标对拍。

双肩对不齐（`porch_line_shift` 偏差在行肩 / `porch_frame_shift` 偏差在场肩）时，横窗拍数只认持久化的采纳侧：

```sh
sh scripts/run_porch_side.sh          # 双向矩阵 + 冷启对调 + 两页同边 + 邻路回归
python3 -m harness.porch_side get      # 查看当前采纳侧（line | frame）
python3 -m harness.porch_side set frame
# API：GET/POST /api/porch-side，POST /api/porch-side/{line|frame}，POST /api/porch-side/accept
```

听行向量 `[14,16]`、听场向量 `[16,14]`，听边对调整表对调；一致肩对照 `compact_base` 两边均 16。选择落盘 `data/runs/porch_side.state`，冷启后通关灯仍认同一采纳侧；该闸已并入 `scripts/run_conj.sh`。

```sh
docker compose up -d --build
# 观测 http://127.0.0.1:9700
# API   http://127.0.0.1:14700/api/health
```

体量：多模块 RTL、4+ 激励、20 夹具、30 策略空桩、11 页中文观测（右侧索引杂志栏，非双槽换皮）。
