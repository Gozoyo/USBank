# 文献笔记：存款需求预测与跨银行借数据

2026-12-10 首轮检索。下面只根据检索到的摘要和页面整理，**引用前请核对全文版本**（同一篇工作论文常有多个版本，标题和日期会不同）。

## A. 存款与利率：为什么要建模负债端行为

- **Drechsler, Savov & Schnabl, "Banking on Deposits: Maturity Transformation without Interest Rate Risk"**（NBER w24582；JF 2021）。银行凭借存款定价权，加息时可以少提高存款利率，这种存款特许权对冲了资产端的久期风险。→ 对应我们的存款 beta，以及无息存款占比 × 利率的交互项。 https://www.nber.org/papers/w24582
- **Drechsler, Savov, Schnabl & Wang, "Deposit franchise runs"**（2023–2025 多个版本）。加息会提高挤兑的可能性，关键在于低 beta 的未保险存款，而不仅仅是“未保险”本身；银行无法同时对冲利率风险和流动性风险。→ 对应我们的未保险占比 × 加息交互项，以及“尾部要从同业借”这一点。 https://pages.stern.nyu.edu/pschnabl/research/DSSW.pdf ；原项目 `inputs/papers/drechsler2023_depositfranchiseruns_w31138.pdf`
- **Argyle, Iverson, Kotter, Nadauld & Palmer, "Sticky Deposits, not Depositors"**（NBER 会议稿，2024-12）。基于上千万个账户的数据：按金额加权，存款流量对利率的反应很弱。→ 解释了为什么正常时期 USB 的存款波动小、预测区间窄。 https://conference.nber.org/conf_papers/f211737/f211737.pdf
- **Li（ECB 货币市场会议，2024）**，存款“易流失程度”（flightiness）。用工具变量估计银行层面存款流量对存款利率的敏感度，并用滚动窗口追踪其随时间的变化。 https://ecb.europa.eu/press/conferences/shared/pdf/20241107_money_markets/Li_paper.pdf

## B. 2023 年挤兑：同业尾部能教会我们什么

- **Cipriani, Eisenbach & Kovner, "Tracing Bank Runs in Real Time"**（FDIC/NY Fed）。用支付数据识别出 2023 年 3 月有 22 家银行遭遇挤兑，远多于实际倒闭的两家。资本率低、未保险存款高且集中的银行更容易被挤兑。→ 支持把资本率、未保险占比作为特征，也支持用 2023Q1 做压力检验。 https://fdic.gov/center-financial-research/tracing-bank-runs-real-time.pdf
- **Cookson et al. (2023)** 以及 NYU 工作稿：2023 年银行倒闭的那几周，大银行的存款增长快于小银行（存款从小银行流向大银行）。→ USB 作为大型银行，在压力期可能反而是存款的接收方，这是一个迁移风险：同业的尾部未必适用于 USB。 https://www.law.nyu.edu/sites/default/files/CDR%20deposits.pdf
- **Giuliana, Panfilo & Peltonen, ESRB WP 153**：欧元区银行在加息周期中存款流量与存款利率的反应，采用双重差分设计。 https://www.esrb.europa.eu/pub/pdf/wp/esrb.wp153.en.pdf
- **NY Fed Staff Report 1175**：存款人结构决定了银行对存款增长和利率变化的反应。 https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr1175.pdf
- **Call Report 未保险存款披露**：资产超过 10 亿美元的银行需要按季报告未保险存款金额，即我们使用的 `DEPUNINS` 字段。

## C. 方法：一个全局模型对比每个序列各自的模型

- **Montero-Manso & Hyndman, "Principles and Algorithms for Forecasting Groups of Time Series: Locality and Globality"**（IJF 2021, 37(4)）。所有序列共用一个模型（全局）往往优于每个序列各建一个（局部）；全局模型的复杂度不随序列数量增长，简单的全局线性模型就很有竞争力。→ 这是“跨银行借数据”最直接的方法论依据，我们的 GL/GX 对 LOCAL 就是对这一点的检验。 https://arxiv.org/abs/2008.00444
- 后续工作提出用聚类或局部化来改进全局模型，与我们的方案 C（相似银行加权）和方案 D（全局 + 局部修正）对应。 https://ar5iv.labs.arxiv.org/html/2012.15059
- 分位数回归的标准参考：Koenker (2005), *Quantile Regression*, Cambridge University Press（教科书，未在本轮检索中核对）。

## D. 原项目已有的相关文献

原项目 `final_project_risk/inputs/papers/` 中已有：Drechsler 2018/2023、Feldberg 2023（LCR 与 SVB）、Granja 2024、Hanson 2024（BPEA）、Halaj 2013（ECB，银行资产配置优化）、Feinstein 2024、Fuster 2026、Drehmann 2026（BIS）。
