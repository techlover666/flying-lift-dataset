# -*- coding: utf-8 -*-
"""按配置重新生成算例。

默认读取同目录的 dataset_config.json；命令行参数可覆盖。
interval 与 windows 既可以是单个数字，也可以是按 n=1..4 的列表。

常用调整：
  --interval 240                    所有 n 用同一个刷新间隔
  --interval 240,120,80,60          各 n 分别用
  --windows 300,180,140,120         各 n 的时间窗
  --out-dir merged_240
"""
import argparse
import importlib.util as u
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name):
    spec = u.spec_from_file_location(name, os.path.join(HERE, name + ".py"))
    m = u.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _as_list(v, k):
    if isinstance(v, (list, tuple)):
        return [float(x) for x in v][:k]
    return [float(v)] * k


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(HERE, "dataset_config.json"))
    ap.add_argument("--interval", default=None, help="数字或逗号列表")
    ap.add_argument("--start", type=float, default=None)
    ap.add_argument("--windows", default=None, help="逗号列表，如 300,180,140,120")
    ap.add_argument("--converted", default=None)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--seed", type=int, default=None)
    a = ap.parse_args()

    cfg = {}
    if os.path.exists(a.config):
        cfg = json.load(open(a.config, encoding="utf-8"))

    start = a.start if a.start is not None else cfg.get("start", 0.0)
    seed = a.seed if a.seed is not None else cfg.get("seed", 0)
    conv = a.converted or cfg.get("converted", "converted_v2")
    outdir = a.out_dir or cfg.get("out_dir", "merged_240")
    if a.windows:
        ws = [float(x) for x in a.windows.split(",")]
    else:
        ws = _as_list(cfg.get("windows", 300), len(a.windows.split(",")) if a.windows else 4)
    if a.interval:
        ivs = [float(x) for x in a.interval.split(",")]
    else:
        ivs = _as_list(cfg.get("interval", 240), 4)

    mb = _load("merge_batches")

    cfiles = sorted(
        os.path.join(HERE, conv, f)
        for f in os.listdir(os.path.join(HERE, conv))
        if f.endswith(".xlsx")
    ) if os.path.isdir(os.path.join(HERE, conv)) else []
    if not cfiles:
        raise SystemExit(
            f"未找到中间目录 {conv}/，请先运行 build_paper_dataset.py（会重新转换 BSRRP 算例）")
    print(f"源算例 {len(cfiles)}；interval={ivs}；windows={ws}")

    outdir_abs = os.path.join(HERE, outdir)
    os.makedirs(outdir_abs, exist_ok=True)
    for i, (iv, w) in enumerate(zip(ivs, ws), 1):
        out = os.path.join(outdir_abs, f"merged_n{i}_360.xlsx")
        mb.merge(cfiles, out, interval=iv, start=start,
                 robots=i, seed=seed, fixed_window=w)


if __name__ == "__main__":
    main()
