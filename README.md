# 飞梯机器人 · 单巷道多层仓库调度数据集（BSRRP 派生）

本仓库用于说明并佐证论文中实验数据的来源：给定原始数据（公开数据集）、转换规则与转换结果，
读者可从原始数据一键复现本文所用的全部算例。

## 1. 数据来源

- **原始数据集**：*Multi-AMR Buffer Storage, Retrieval, and Reshuffling Problem Dataset*
  （Karlsruhe Institute of Technology，2026-03-25），DOI：
  [`10.5281/zenodo.19222950`](https://doi.org/10.5281/zenodo.19222950)，许可 CC-BY-4.0。
- **配套论文**：Disselnmeyer M, Bömer T, Dörr L, Amberg B, Meyer A.
  *The Multi-AMR Buffer Storage, Retrieval, and Reshuffling Problem: Exact and Heuristic Approaches*.
  arXiv:2603.26542；IJPR 2026, DOI: 10.1080/00207543.2026.2702050.

> 原始数据包含 **9 703** 个输入算例（压缩包 43 MB，解压后约 993 MB）。
> 本仓库只保留本文实际用到的 **13 个**算例（约 105 KB），其余请从 Zenodo 上述 DOI 获取。

## 2. 仓库结构

```
.
├─ build_paper_dataset.py    # 一键复现：取样 → 转换 → 合并
├─ convert_bsrrp_to_rack.py  # 转换规则：BSRRP 算例 → 多层货架算例
├─ merge_batches.py          # 合并规则：13 个算例 → 分批刷新任务池算例
├─ make_dataset.py           # 按 dataset_config.json 重新合并（需先有 converted_v2）
├─ dataset_config.json       # 参数（interval / windows / seed / source_root）
├─ source_instances/         # 13 个原始算例（路径与 Zenodo 原包一致）
├─ merged_125/               # 最终算例：n=1..4 各一份（xlsx + json）
└─ docs/
   ├─ 数据来源与处理说明.md          # 完整的数据处理链
   └─ 论文正文_数据来源与算例构造.md   # 可直接排入论文的正文段落
```

## 3. 复现

```bash
pip install -r requirements.txt
python build_paper_dataset.py
```

运行后会生成 `converted_v2/`（中间产物）与 `merged_125/`（最终算例），
后者应与仓库中提交的 `merged_125/` 完全一致。

## 4. 转换规则（摘要）

| 步骤 | 做法 |
|---|---|
| 取样 | 在原始数据的 `8x3` 布局、`tw_length_50`、`fleet_size_2` 中按路径排序取前 13 个 |
| 几何 | 替换为本文货架：巷道 01，16 层 × 40 列 × 进深 1/2，共 1 200 个储位；第 1 层进深 2、列号 %4∈{1,2,3} 的 30 个位置为缓存位 |
| 任务 | `arrival` 窗 → 入库（缓存位→储位）；`retrieval` 窗 → 出库（储位→缓存位）；移库（储位→储位）按 0.2 概率在入库与出库之间插入 |
| 初始库存 | 原始 `initial_state` ∪ `arrival_start<0` 的料箱 |
| 时间 | 1 tick = 2 s；合并时改为“批次刷新时刻 + 统一时间窗” |
| 合并 | 13 个算例 → 13 个批次，第 b 批在 $b\Delta_n$ 一次性下发；窗 $=1.25\Delta_n$ |
| 机器人数 | n = 1、2、3、4 四份，任务流相同，仅时间参数与机器人数不同 |

参数（`dataset_config.json`）：

| n | 刷新间隔 Δ | 时间窗 |
|---|---|---|
| 1 | 240 s | 300 s |
| 2 | 120 s | 150 s |
| 3 | 80 s | 100 s |
| 4 | 60 s | 75 s |

## 5. 最终算例规格

- 批次：**13**；任务：**350**（入库 104 / 出库 208 / 移库 38）
- 容器：**208**；初始库存：**104**；储位：**1 200**；缓存位：**30**
- 每批任务 24～29 条，单条平均工时 8.80 s，名义负荷率约 0.99

## 6. 引用

```bibtex
@dataset{disselnmeyer2026bsrrp,
  author    = {Disselnmeyer, Max and B{\"o}mer, Thomas and D{\"o}rr, Laura and
               Amberg, Bastian and Meyer, Anne},
  title     = {Multi-AMR Buffer Storage, Retrieval, and Reshuffling Problem Dataset},
  year      = {2026},
  publisher = {Zenodo},
  doi       = {10.5281/zenodo.19222950}
}

@article{disselnmeyer2026bsrrp_article,
  author  = {Disselnmeyer, Max and B{\"o}mer, Thomas and D{\"o}rr, Laura and
             Amberg, Bastian and Meyer, Anne},
  title   = {The Multi-AMR Buffer Storage, Retrieval, and Reshuffling Problem:
             Exact and Heuristic Approaches},
  journal = {arXiv:2603.26542 / International Journal of Production Research},
  year    = {2026},
  doi     = {10.1080/00207543.2026.2702050}
}
```

## 7. 许可

- 原始数据集（`source_instances/` 中的数据）采用 **CC-BY-4.0**，需保留原作者署名。
- 派生数据（`merged_125/`、`converted_v2/`）同源，同样按 **CC-BY-4.0** 提供，署名见第 6 节。
- 本仓库代码采用 **MIT** 许可，见 `LICENSE`。

详见 `LICENSE-DATA.md`。
