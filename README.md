# USBank：U.S. Bancorp 预测驱动的动态 ALM 系统

MATH 583 期末项目的扩展：研究对象是 U.S. Bancorp（USB），从原来的“流动性缓冲配置 LP”扩展为“两个预测模型 + 两个计算模型”的资产负债管理系统。训练时可以借用其他银行的数据；**2026 年为样本外**，其余年份为样本内。

| 模块 | 内容 | 状态 |
|---|---|---|
| Model 1 · F1 利率曲线 | Nelson–Siegel 因子；**VAR 对比 XGBoost**，RW 和远期曲线作为基准；输出中心预测和误差扇形 | v3 |
| Model 2 · F2 流动性需求 | **以利率情景为条件**的存款分位数（主模型为 XGB，线性方程用于解释），向大银行借数据，考虑发布延迟；1985–2025 年 H.8 长历史检验了存款渠道 | v4 |
| Model 3 · C1 资产负债表 | 显式现金流记账，A = L + E 每季度断言；NII、AOCI、CET1（含 / 不含 AOCI）；互换的利息与保证金现金流；**流动性执行模块**（季内现金 ≥ 0：额度 → 国库券 → 回购/FHLB → 国债 → MBS） | v5 |
| Model 4 · C2 优化 | max 经济回报，s.t. 对所有情景 s 满足 C(x,s) ≥ C_min、LCR（**硬约束，三阶段字典序 LP**）、抵押品、交易规模、CET1 冲击上限；5 档资产加 pay-fixed 互换（含 MBS 基差冲击） | v4 |

- **System v5 report (English, latest)**: [docs/system_v5_report_en.md](docs/system_v5_report_en.md) — Liquidity Execution Module, constraint attribution (slack / shadow price / binding frequency), forecast shrinkage, robustness grid, validation chain and a pre-registered forward test ([docs/forward_test_preregistration.md](docs/forward_test_preregistration.md))
- 系统 v4 报告：[docs/system_v4_report.md](docs/system_v4_report.md)：硬约束、利率→存款长历史、互换、**预注册的严格样本外检验**（[docs/oos_preregistration.md](docs/oos_preregistration.md)）、与 USB 真实报表的对比
- 系统 v3 报告：[docs/system_v3_report.md](docs/system_v3_report.md)
- 系统 v2 报告（F1 文献调研、F2 精简）：[docs/system_v2_report.md](docs/system_v2_report.md)
- 系统 v1 报告：[docs/system_v1_report.md](docs/system_v1_report.md)
- 设计文档：[docs/design.md](docs/design.md) · F2 实验报告：[docs/f2_experiment_report.md](docs/f2_experiment_report.md) · 文献：[docs/literature.md](docs/literature.md)

## 复现

```bash
pip install -r requirements.txt
python src/collect_data.py          # FDIC BankFind（318 家银行，2005Q1–2026Q3）+ FRED
python src/build_panel.py           # data/processed/panel.csv
python src/f2_experiment.py dev     # 滚动回测，目标季度 2015Q1–2025Q4（约 4 分钟）
python src/f2_experiment.py holdout # 冻结于 2025Q4，2026Q1–Q3，只运行一次
python src/f2_analysis.py           # 显著性检验、图
python src/f2_core_table.py         # 核心方程系数表
python src/f1_rates.py dev          # F1 滚动回测（约 1 分钟）
python src/f1_rates.py holdout      # F1 2026 留出期，只运行一次
python src/collect_data.py usb_extra # USBNA 抵押品、RWA、CET1、证券结构
python src/f2_conditional.py dev    # F2 条件预测（F1→F2 传导）
python src/f2_conditional.py holdout
python src/backtest.py dev          # C1+C2 策略回测，2022Q3–2025Q3
python src/backtest.py holdout      # 2025Q4–2026Q2，只运行一次
python src/backtest.py dev loan_lendable=0.1 c_min_dep=0.05   # 抵押品稀缺（敏感性分析）
python src/backtest.py holdout loan_lendable=0.1 c_min_dep=0.05
python src/bt_robustness.py dev     # 按季度 block bootstrap（基准、不用互换、抵押品稀缺）
python src/bt_figure.py
python src/rq2_macro.py             # v4：1985–2025 利率→存款（H.8）
python src/f2_variants.py           # v4：F2 模型筛选（只用开发样本）
python src/backtest.py oos          # v4：预注册的严格 OOS，2015Q1–2022Q2（已运行一次）
python src/bt_robustness.py oos
python src/compare_usb.py           # v4：USB 真实报表 vs 模型
python src/v5_experiments.py        # v5：约束归因、F2 何时起作用、稳健性网格
python src/forward_test.py          # v5：记录 2026Q3 前瞻决策（结果待 2026Q4 数据）
python tests/test_alm.py
```

## 目录

```
src/        数据收集、F1、F2、C1/C2（alm.py）、回测（backtest.py）
tests/      引擎与 LP 的检验
data/raw/   FDIC 与 FRED 原始数据（可以用 collect_data.py 重新下载）
results/    预测、汇总表、检验、图
docs/       设计、实验报告、文献
```

所有分配和预测都是模型输出，不代表 USB 的实际政策。
