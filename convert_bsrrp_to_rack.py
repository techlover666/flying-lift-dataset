# -*- coding: utf-8 -*-
"""
把 BSRRP 数据集（Multi-AMR Buffer Storage, Retrieval and Reshuffling Problem）
改造成本文（单巷道多层立体仓库、多飞梯机器人）的算例格式。

用法：
  python convert_bsrrp_to_rack.py --input <bsrrp实例.json> --out <输出目录>
        [--scale 2.0] [--reshuffle-ratio 0.2] [--seed 0] [--refresh 5.0]

映射说明：
  · 几何：固定本文货架  01 巷道 / 16 层 / 40 列 / 进深 1-2，缓存位 30 个（第 1 层进深 2，列号 %4∈{1,2,3}）
  · 机器人：取 BSRRP 的 fleet_size
  · 任务：
        arrival 窗  -> 入库任务（缓存位 -> 储位）
        retrieval 窗 -> 出库任务（储位 -> 缓存位）
        reshuffle   -> 按比例自动生成的移库任务（储位 -> 储位）
  · 初始库存：BSRRP initial_state 中已有的料箱；arrival_start<0 的料箱视为初始在库
  · 时间：scale 秒/tick（默认 2.0，即 30 tick 的窗口 -> 60 s）
"""
import argparse
import json
import os
import random
import re

import pandas as pd

AISLE = "01"
LAYERS, COLS = 16, 40
BUFFER_COLS = [c for c in range(1, COLS + 1) if c % 4 in (1, 2, 3)]


def code(layer, col, depth):
    return f"01{layer:02d}{col:05d}.{depth}"


SLOTS = [code(L, c, d) for L in range(2, LAYERS + 1)
         for c in range(1, COLS + 1) for d in (1, 2)]          # 1200 个高层储位
BUFFERS = [code(1, c, 2) for c in BUFFER_COLS]                  # 30 个缓存位


def collect_init_ids(state):
    """从 BSRRP 的 initial_state 里递归取出非零料箱 id"""
    out = set()

    def walk(x):
        if isinstance(x, dict):
            for y in x.values():
                walk(y)
        elif isinstance(x, list):
            for y in x:
                walk(y)
        elif x:
            out.add(int(x))
    walk(state)
    return out


def convert(path, outdir, scale=2.0, reshuffle_ratio=0.2, seed=None, refresh=None,
            name=None):
    d = json.load(open(path, encoding="utf-8"))
    seed = int(d.get("seed", 0)) if seed is None else seed
    rng = random.Random(seed)

    fleet = int(d.get("fleet_size", 1))
    uls = d["unit_loads"]
    init_ids = collect_init_ids(d.get("initial_state", {}))
    # arrival_start<0 表示 t=0 前就已到货，同样属于初始库存
    for u in uls:
        if u.get("arrival_start") is not None and u["arrival_start"] < 0:
            init_ids.add(int(u["id"]))

    # ---- 给每个料箱分配一个“家”储位（互不重复），另留一批空位给移库 ----
    pool = SLOTS[:]
    rng.shuffle(pool)
    home = {}
    for u in uls:
        home[int(u["id"])] = pool.pop()
    init_home = dict(home)          # 初始库存用“移库之前”的位置

    # ---- 机器人起点：第 2 层、第 1..n 列、进深 1 ----
    starts = [code(2, c, 1) for c in range(1, min(fleet, COLS) + 1)]

    tasks = []

    def add(kind, load, src, dst, release, window):
        tasks.append(dict(kind=kind, load=int(load), src=src, dst=dst,
                          release=float(max(0.0, release)),
                          window=float(max(window, 1.0))))

    for u in uls:
        uid = int(u["id"])
        a0, a1 = u.get("arrival_start"), u.get("arrival_end")
        r0, r1 = u.get("retrieval_start"), u.get("retrieval_end")
        arriving = (uid not in init_ids) and (a0 is not None and a0 >= 0)

        # 入库：arrival 窗
        if arriving:
            add("入库", uid, rng.choice(BUFFERS), home[uid],
                a0 * scale, (a1 - a0) * scale)

        # 移库：在 arrival 完成后、retrieval 开始前插入一次
        moved = False
        if reshuffle_ratio > 0 and r0 is not None and rng.random() < reshuffle_ratio:
            s0 = a1 if (arriving and a1 is not None) else 0.0
            if r0 > s0 + 20:
                t_move = rng.uniform(s0 + 10, r0 - 10)
                new_slot = pool.pop()
                add("移库", uid, home[uid], new_slot, t_move * scale,
                    (r1 - r0 if r1 else 30) * scale)
                home[uid] = new_slot
                moved = True

        # 出库：retrieval 窗
        if r0 is not None:
            add("出库", uid, home[uid], rng.choice(BUFFERS),
                r0 * scale, (r1 - r0) * scale)

    # ---- 排序 + 编号 ----
    tasks.sort(key=lambda t: (t["release"], t["kind"], t["load"]))
    prefix = {"入库": "MIT", "出库": "MOT", "移库": "MRT"}
    rows = []
    for i, t in enumerate(tasks, 1):
        rel = t["release"]
        if refresh:
            rel = (int(rel // refresh) + 1) * refresh if rel % refresh else rel
        rows.append({
            "任务编号": f"{prefix[t['kind']]}{i:04d}",
            "任务类型": t["kind"],
            "容器编号": t["load"],
            "起始点": t["src"],
            "目的点": t["dst"],
            "接收时间（s）": round(rel, 2),
            "时间窗（s）": round(t["window"], 2),
            "最晚开始（s）": round(rel + t["window"], 2),
        })
    df = pd.DataFrame(rows)

    # ---- 初始库存（要在移库改写 home 之前记录） ----
    inv = [{"储位编码": init_home[int(u["id"])], "容器编号": int(u["id"])}
           for u in uls if int(u["id"]) in init_ids]

    # ---- JSON ----
    inst = {
        "instance": os.path.splitext(os.path.basename(path))[0],
        "source": {
            "dataset": "BSRRP (Multi-AMR Buffer Storage, Retrieval and Reshuffling Problem)",
            "doi": "10.5281/zenodo.19222950",
            "origin_file": path.replace("\\", "/"),
            "layout": d.get("layout_file"),
            "fleet_size": fleet,
            "time_window_length": d.get("time_window_length"),
            "seed": d.get("seed"),
            "seconds_per_tick": scale,
            "reshuffle_ratio": reshuffle_ratio,
        },
        "geometry": {
            "aisle": AISLE, "spans": 10, "cols_per_span": 4, "cols": COLS,
            "layers": LAYERS, "depths": [1, 2], "n_buffers": len(BUFFERS),
            "buffer_rule": "第1层、进深2、列号%4∈{1,2,3}",
        },
        "robots": {"n": fleet, "start": starts, "speed_h": 3.0, "speed_v": 2.0,
                   "pick_s": 3.7, "place_s": 2.75, "rotate_s": 1.7},
        "initial_inventory": inv,
        "tasks": rows,
    }

    os.makedirs(outdir, exist_ok=True)
    base = name or os.path.splitext(os.path.basename(path))[0]
    jpath = os.path.join(outdir, f"{base}.json")
    xpath = os.path.join(outdir, f"{base}.xlsx")
    json.dump(inst, open(jpath, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # ---- xlsx ----
    notes = pd.DataFrame([
        ["来源", "BSRRP 数据集（10.5281/zenodo.19222950）"],
        ["几何", "01 巷道 / 16 层 / 40 列 / 进深 1、2；缓存位 30 个（第 1 层进深 2）"],
        ["机器人", f"{fleet} 台；起点第 2 层第 1..{fleet} 列"],
        ["任务映射", "arrival 窗→入库；retrieval 窗→出库；移库按比例自动生成"],
        ["时间换算", f"1 tick = {scale} s"],
        ["任务数", f"入库 {sum(1 for t in rows if t['任务类型']=='入库')}、"
                   f"出库 {sum(1 for t in rows if t['任务类型']=='出库')}、"
                   f"移库 {sum(1 for t in rows if t['任务类型']=='移库')}"],
        ["初始库存", f"{len(inv)} 个料箱"],
    ], columns=["项目", "说明"])
    with pd.ExcelWriter(xpath) as w:
        df.to_excel(w, sheet_name="任务表", index=False)
        pd.DataFrame(inv).to_excel(w, sheet_name="初始库存", index=False)
        notes.to_excel(w, sheet_name="转换说明", index=False)

    print(f"[ok] {base}: {len(rows)} 任务 "
          f"(入库{sum(1 for t in rows if t['任务类型']=='入库')}/"
          f"出库{sum(1 for t in rows if t['任务类型']=='出库')}/"
          f"移库{sum(1 for t in rows if t['任务类型']=='移库')})，"
          f"{fleet} 台机器人，初始库存 {len(inv)}")
    print("     ->", jpath)
    print("     ->", xpath)
    return jpath, xpath


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", default="converted")
    ap.add_argument("--scale", type=float, default=2.0)
    ap.add_argument("--reshuffle-ratio", type=float, default=0.2)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--refresh", type=float, default=None,
                    help="任务池刷新间隔（秒），给定时把接收时间向上取整到刷新时刻")
    a = ap.parse_args()
    convert(a.input, a.out, a.scale, a.reshuffle_ratio, a.seed, a.refresh)
