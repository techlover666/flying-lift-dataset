# -*- coding: utf-8 -*-
"""一键复现论文数据集。

流程：
  1) 从 BSRRP 原始数据取 13 个算例（8x3 / tw_length_50 / fleet_size_2，排序取前 13）
  2) 逐个转换（convert_bsrrp_to_rack.py，scale=2 s/tick，移库比例 0.2）
  3) 按 dataset_config.json 的 interval / windows 合并成 n=1..4 四个算例

原始数据路径由 dataset_config.json 的 source_root 指定。
"""
import glob
import importlib.util as u
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name):
    spec = u.spec_from_file_location(name, os.path.join(HERE, name + ".py"))
    m = u.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


cv = _load("convert_bsrrp_to_rack")
mb = _load("merge_batches")

cfg = json.load(open(os.path.join(HERE, "dataset_config.json"), encoding="utf-8"))
K = int(cfg.get("k", 13))

SRC = cfg.get("source_root", "bsrrp_dataset/bsrrp_dataset-master/inputsBSRR")
ROOT = os.path.join(HERE, *[p for p in re.split(r"[\\/]", str(SRC)) if p])
OUTDIR = os.path.join(HERE, "converted_v2")

cands = sorted(glob.glob(os.path.join(ROOT, "8x3", "**", "tw_length_50", "**",
                                      "fleet_size_2", "*.json"), recursive=True))
print("候选", len(cands))
if not cands:
    raise SystemExit(f"未找到源算例，请检查 source_root: {ROOT}")

files = []
for i, p in enumerate(cands[:K]):
    seed = re.search(r"[\\/](\d+)\.json$", p).group(1)
    ad = re.search(r"access_directions_(\d+)", p).group(1)
    asmax = re.search(r"as_max_(\d+)", p).group(1)
    nm = f"8x3_tw50_n2_ad{ad}_as{asmax}_s{seed}"
    jp, _ = cv.convert(p, OUTDIR, float(cfg.get("scale", 2.0)),
                       float(cfg.get("reshuffle_ratio", 0.2)), i, None, name=nm)
    files.append(os.path.join(OUTDIR, nm + ".xlsx"))
print("转换", len(files), "个文件")

ivs = cfg["interval"] if isinstance(cfg["interval"], list) else [cfg["interval"]] * len(cfg["windows"])
ws = cfg["windows"]
outdir = cfg.get("out_dir", "merged_125")
OUT2 = os.path.join(HERE, outdir)
os.makedirs(OUT2, exist_ok=True)

for n, (iv, w) in enumerate(zip(ivs, ws), 1):
    out = os.path.join(OUT2, f"merged_n{n}_360.xlsx")
    mb.merge(files, out, interval=float(iv), start=float(cfg.get("start", 0.0)),
             robots=n, seed=int(cfg.get("seed", 0)), fixed_window=float(w))
