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

## E. F1 利率：业界与文献的做法（2026-12-11 补充检索）

- **BCBS (2016), *Interest rate risk in the banking book*（d368），Annex 2**：六个标准利率冲击情景（平行上/下、陡峭化、平坦化、短端上/下），用于计算 ΔEVE 和 ΔNII。美元冲击幅度为平行 200bp、短端 300bp、长端 150bp。2023/2024 年的修订（d578；欧盟 2024/856）改为各币种本地校准、按 25bp 取整。→ `alm.py::irrbb_scenarios`。 https://www.bis.org/bcbs/publ/d578.pdf ；https://eur-lex.europa.eu/eli/reg_del/2024/856/oj
- **Adrian, Crump & Moench (2013), "Pricing the Term Structure with Linear Regressions"**, *Journal of Financial Economics* 110(1)。五因子无套利模型，用三步线性回归估计；纽约联储按日、按月公布期限溢价和风险中性收益率，政策分析中广泛使用。→ F1 的 TPF 模型和回测的 M5。 https://www.newyorkfed.org/research/staff_reports/sr340.html ；https://libertystreeteconomics.newyorkfed.org/2014/05/treasury-term-premia-1961-present/
- **Christensen, Diebold & Rudebusch (2011), "The affine arbitrage-free class of Nelson–Siegel term structure models"**, *Journal of Econometrics* 164(1), 4–20。AFNS 模型，在保留 NS 载荷结构的同时施加无套利约束。本版未实现，列为可选扩展。 https://www.nber.org/papers/w13611
- **Diebold & Li (2006)**, *Journal of Econometrics* 130：动态 NS 模型，每个因子各自做 AR(1)。→ F1 的 AR 模型（未在本轮检索中核对全文）。
- **美联储 SEP 点阵图中位数**（FRED `FEDTARMD`）：只有年末值，每年更新 4 次；要避免前视偏差需要使用 ALFRED 的历史版本，因此本版未采用。 https://fred.stlouisfed.org/data/FEDTARMD
- 业界 ALM：基准曲线用市场隐含的远期曲线，再叠加冲击或渐进式变动（例如 Oracle OFSAA 文档中的“基准情景 + 冲击”结构；USB 10-K Exhibit 13 Table 20）。 https://docs.oracle.com/en/industries/financial-services/ofs-analytical-applications/analytical-applications-infrastructure/812/cferg/standardized-approach-shocks.html

## F. 存款渠道、银行脆弱性、对冲与流动性压力测试（2026-12-11，v4 补充）

- **Drechsler, Savov & Schnabl (2017), "The Deposits Channel of Monetary Policy"**, *QJE* 132(4), 1819–1876。政策利率上升会拉大存款利差，存款流出；活期和储蓄存款反应最强，在集中度高的市场更强。→ RQ2 的理论基础；`rq2_macro.py` 用 H.8 数据检验了这一点。 https://www.nber.org/papers/w22152
- **Jiang, Matvos, Piskorski & Seru (2023), "Monetary Tightening and U.S. Bank Fragility in 2023"**, NBER w31048（后发表于 *JFE* 2024）。加息使银行资产按市值损失约 2.2 万亿美元，且大多没有对冲；未保险存款 / 资产的比例决定了挤兑风险。→ F2 的未保险存款交互项；C2 的 AOCI/CET1 约束。 https://www.nber.org/papers/w31048
- **McPhail, Schnabl & Tuckman, "Do Banks Hedge Using Interest Rate Swaps?"** NBER w31166。互换头寸对银行整体利率风险的对冲作用很小，银行主要依靠存款特许权。→ C2 的互换设上限，并加入基差冲击。 https://www.nber.org/papers/w31166
- **12 CFR 252.35（Regulation YY）**：流动性压力测试必须覆盖隔夜、30 天、90 天和 1 年；缓冲按 30 天净压力现金流需求计算。→ 90 天存活约束加 30 天 LCR。 https://www.ecfr.gov/current/title-12/chapter-II/subchapter-A/part-252/subpart-D
- **Kusy & Ziemba (1986), "A Bank Asset and Liability Management Model"**, *Operations Research* 34(3), 356–376。银行 ALM 的多期随机线性规划。→ C2 是它的单期滚动、情景约束版本。 https://ideas.repec.org/a/inm/oropre/v34y1986i3p356-376.html
- **FDIC Supervisory Insights, "Developing Key Assumptions for Analyzing Interest Rate Risk"**：非到期存款的 beta 与衰减率是最难也最关键的假设。 https://fdic.gov/bank-examinations/developing-key-assumptions-analysis-interest-rate-risk
