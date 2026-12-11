# USBank：U.S. Bancorp 预测驱动的动态 ALM 系统

MATH 583 期末项目的扩展：研究对象是 U.S. Bancorp（USB），从原来的“流动性缓冲配置 LP”扩展为“两个预测模型 + 两个计算模型”的资产负债管理系统。训练时可以借用其他银行的数据；**2026 年为样本外**，其余年份为样本内。

| 模块 | 内容 | 状态 |
|---|---|---|
| F1 利率曲线预测 | Nelson–Siegel 因子；随机游走 / 远期曲线 / VAR / XGBoost | **v1 完成** |
| **F2 流动性需求预测** | 跨银行面板，分位数预测；USB 用“全局模型 + 收缩修正” | **首轮实验完成** |
| C1 资产负债表引擎 | 存量-流量一致，A = L + E 由代码断言，有测试 | **v1 完成** |
| C2 优化引擎 | CVaR-LP，每季度滚动；策略回测 M0–M4 | **v1 完成** |

- 设计文档：[docs/design.md](docs/design.md)
- **系统 v1 报告（F1/C1/C2/回测）**：[docs/system_v1_report.md](docs/system_v1_report.md)
- F2 实验报告：[docs/f2_experiment_report.md](docs/f2_experiment_report.md)
- 文献笔记：[docs/literature.md](docs/literature.md)

## 复现

```bash
pip install -r requirements.txt
python src/collect_data.py          # FDIC BankFind（318 家银行，2005Q1–2026Q3）+ FRED
python src/build_panel.py           # data/processed/panel.csv
python src/f2_experiment.py dev     # 滚动回测，目标季度 2015Q1–2025Q4（约 4 分钟）
python src/f2_experiment.py holdout # 冻结于 2025Q4，2026Q1–Q3，只运行一次
python src/f2_analysis.py           # 显著性检验、图
python src/f1_rates.py dev          # F1 滚动回测（约 1 分钟）
python src/f1_rates.py holdout      # F1 2026 留出期，只运行一次
python src/backtest.py dev          # C1+C2 策略回测，2022Q3–2025Q3
python src/backtest.py holdout      # 2025Q4–2026Q2，只运行一次
python src/backtest.py dev stress_overlay=1.0   # 敏感性分析示例
python src/bt_figure.py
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
