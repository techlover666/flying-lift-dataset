# -*- coding: utf-8 -*-
"""
把多个已转换的算例（xlsx）合并成一个「按批次刷新任务池」的算例。

规则：
  · 第 b 批（b 从 0 起）在 时刻 = start + b * interval 秒 一次性放出该文件全部任务
  · 接收时间 = 该批刷新时刻；时间窗保持不变；最晚开始 = 接收时间 + 时间窗
  · 每批的储位/容器编号重新映射，保证跨批次不冲突；缓存位（第1层）不重映射
  · 初始库存取各批初始库存的并集（在 t=0 即在场）

用法：
  python merge_batches.py --files a.xlsx b.xlsx c.xlsx --out merged.xlsx \
      --interval 300 --start 0
  python merge_batches.py --pattern "converted/*.xlsx" --out merged.xlsx --interval 300
"""
import argparse
import glob
import json
import os
import random
import re

import pandas as pd

CODE_RE = re.compile(r"^(\d{2})(\d{2})(\d{5})\.(\d)$")
BUFFER_LAYER = "01"


def is_buffer(code):
    m = CODE_RE.match(str(code))
    return bool(m) and m.group(2) == BUFFER_LAYER


def make_slot_pool():
    return [f"01{L:02d}{c:05d}.{d}" for L in range(2, 17)
            for c in range(1, 41) for d in (1, 2)]


def merge(files, out_xlsx, out_json=None, interval=300.0, start=0.0,
          robots=None, seed=0, window_scale=1.0, fixed_window=None):
    rng = random.Random(seed)
    pool = make_slot_pool()
    rng.shuffle(pool)

    all_tasks = []
    inv = []
    batch_rows = []
    map_rows = []
    next_container = 1

    for b, f in enumerate(files):
        df = pd.read_excel(f, sheet_name="任务表", dtype=str)
        invd = pd.read_excel(f, sheet_name="初始库存", dtype=str)
        t_b = start + b * interval

        # 本批的容器编号重映射
        cid_map = {}
        for old in pd.unique(pd.concat([df["容器编号"], invd["容器编号"]]).dropna()):
            key = str(old)
            if key not in cid_map:
                cid_map[key] = next_container
                map_rows.append({"批次": b + 1, "原容器编号": key,
                                 "新容器编号": next_container})
                next_container += 1

        # 本批用到的储位（非缓存位）重映射
        used = set()
        for col in ("起始点", "目的点"):
            for v in df[col].dropna():
                if not is_buffer(v):
                    used.add(str(v))
        for v in invd["储位编码"].dropna():
            if not is_buffer(v):
                used.add(str(v))
        slot_map = {}
        for old in sorted(used):
            slot_map[old] = pool.pop()

        def remap_slot(v):
            v = str(v)
            return v if is_buffer(v) else slot_map.get(v, v)

        # 任务
        for _, r in df.iterrows():
            all_tasks.append({
                "批次": b + 1,
                "原任务编号": str(r["任务编号"]),
                "任务类型": str(r["任务类型"]),
                "容器编号": cid_map[str(r["容器编号"])],
                "起始点": remap_slot(r["起始点"]),
                "目的点": remap_slot(r["目的点"]),
                "接收时间（s）": round(t_b, 2),
                "时间窗（s）": (fixed_window if fixed_window is not None
                                 else float(r["时间窗（s）"]) * window_scale),
                "_orig": b,
            })

        # 初始库存
        for _, r in invd.iterrows():
            inv.append({
                "储位编码": remap_slot(r["储位编码"]),
                "容器编号": cid_map[str(r["容器编号"])],
            })

        batch_rows.append({
            "批次": b + 1,
            "刷新时刻（s）": round(t_b, 2),
            "源文件": os.path.basename(f),
            "任务数": len(df),
            "入库": int((df["任务类型"] == "入库").sum()),
            "出库": int((df["任务类型"] == "出库").sum()),
            "移库": int((df["任务类型"] == "移库").sum()),
        })

    all_tasks.sort(key=lambda t: (t["批次"], t["原任务编号"]))
    prefix = {"入库": "MIT", "出库": "MOT", "移库": "MRT"}
    rows = []
    for i, t in enumerate(all_tasks, 1):
        rel = t["接收时间（s）"]
        rows.append({
            "批次": t["批次"],
            "任务编号": f"{prefix[t['任务类型']]}{i:04d}",
            "任务类型": t["任务类型"],
            "容器编号": t["容器编号"],
            "起始点": t["起始点"],
            "目的点": t["目的点"],
            "接收时间（s）": rel,
            "时间窗（s）": t["时间窗（s）"],
            "最晚开始（s）": round(rel + t["时间窗（s）"], 2),
        })
    tasks_df = pd.DataFrame(rows)

    batches_df = pd.DataFrame(batch_rows)
    inv_df = pd.DataFrame(inv)
    map_df = pd.DataFrame(map_rows)
    n_robots = robots if robots is not None else 2
    robot_starts = [f"01{2:02d}{c:05d}.1" for c in range(1, n_robots + 1)]
    robots_df = pd.DataFrame({"机器人编号": list(range(1, n_robots + 1)),
                              "起始位置": robot_starts})

    notes = pd.DataFrame([
        ["规则", "每批任务在刷新时刻一次性进入任务池（接收时间=刷新时刻）"],
        ["刷新间隔", f"{interval} s"],
        ["起始时刻", f"{start} s"],
        ["时间窗", (f"统一 {fixed_window:g} s（批次窗口）；最晚开始 = 接收时间 + 时间窗"
                    if fixed_window is not None
                    else f"源文件时间窗 × {window_scale:g}；最晚开始 = 接收时间 + 时间窗")],
        ["初始库存", "各批初始库存的并集（t=0 即在场）"],
        ["编号", "容器编号、储位编码跨批重新映射以避免冲突；任务编号全局重编"],
        ["批次数", str(len(batch_rows))],
        ["总任务数", str(len(rows))],
        ["机器人数量", str(n_robots)],
    ], columns=["项目", "说明"])

    os.makedirs(os.path.dirname(os.path.abspath(out_xlsx)) or ".", exist_ok=True)
    with pd.ExcelWriter(out_xlsx) as w:
        tasks_df.to_excel(w, sheet_name="任务表", index=False)
        inv_df.to_excel(w, sheet_name="初始库存", index=False)
        batches_df.to_excel(w, sheet_name="批次表", index=False)
        robots_df.to_excel(w, sheet_name="机器人", index=False)
        map_df.to_excel(w, sheet_name="容器映射", index=False)
        notes.to_excel(w, sheet_name="转换说明", index=False)

    if out_json is None:
        out_json = os.path.splitext(out_xlsx)[0] + ".json"
    obj = {
        "instance": os.path.splitext(os.path.basename(out_xlsx))[0],
        "geometry": {"aisle": "01", "cols": 40, "layers": 16, "depths": [1, 2],
                     "n_buffers": 30},
        "robots": {"n": n_robots, "start": robot_starts},
        "batch_interval_s": interval,
        "batches": batch_rows,
        "initial_inventory": inv,
        "tasks": rows,
    }
    json.dump(obj, open(out_json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(f"[ok] {len(batch_rows)} 批，共 {len(rows)} 条任务，"
          f"最后一刻 {batch_rows[-1]['刷新时刻（s）']} s")
    print("     ->", out_xlsx)
    print("     ->", out_json)
    return out_xlsx, out_json


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--files", nargs="*", default=None)
    ap.add_argument("--pattern", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--json", default=None)
    ap.add_argument("--interval", type=float, default=300.0, help="批次刷新间隔（s）")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--robots", type=int, default=None)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--window-scale", type=float, default=1.0, help="时间窗缩放系数")
    ap.add_argument("--window", type=float, default=None,
                    help="统一时间窗（秒）；给定时忽略 --window-scale")
    a = ap.parse_args()

    files = a.files or []
    if a.pattern:
        files += sorted(glob.glob(a.pattern))
    if not files:
        raise SystemExit("需要 --files 或 --pattern")
    merge(files, a.out, a.json, a.interval, a.start, a.robots, a.seed,
          a.window_scale, a.window)
