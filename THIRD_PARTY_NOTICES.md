# THIRD_PARTY_NOTICES · 开源对标、第三方组件与自研边界说明

遵循《工作规范.md》第 2 条，本项目在架构演进与算法研发过程中坚持“先调研对标、合规借鉴思路、严守原创边界”。以下列明已参考的学术方法、同质开源项目与所依赖的第三方开源组件许可及自研创新边界。

---

## 一、第三方运行时与测试依赖组件（宽松开源许可）

| 组件名称 | 用途 | 许可证 | 复用范围 |
|---|---|---|---|
| **Flask / Werkzeug / Gunicorn** | 本地与 Render 云端 Web 服务、同源防护与反向代理适配 | BSD-3-Clause / MIT | 标准 Web 框架调用 |
| **Requests** | 体彩官方公开查询接口 HTTP 会话请求 | Apache-2.0 | 标准 HTTP 客户端 |
| **NumPy** | 泊松/Dixon-Coles 比分矩阵运算与五年同赔向量化核密度检索 | BSD-3-Clause | 数值矩阵计算 |
| **Cryptography** | 本机至 Render 云端单向研究缓存同步的 Ed25519 公私钥签名校验 | Apache-2.0 OR BSD-3-Clause | 标准数字签名原语 |
| **Penaltyblog**（隔离研究环境 `.research-env`） | 仅在离线基准对照中调用统计泊松模块生成历史独立基线 `decision-prior-v1.json` | MIT | 仅离线先验基准对照，线上服务零耦合 |
| **Playwright (`playwright-core`)** | Edge 桌面与 390px 窄屏无溢出端到端自动化验收 | Apache-2.0 | 仅本地自动化测试脚本 |

*注：本项目未引入任何 GPL / AGPL 强传染协议业务代码。*

---

## 二、同类开源项目与学术文献对标拆解（思路借鉴 vs 自研创新点）

| 对标项目 / 文献 | 借鉴的设计思路 | 本项目自研实现与差异化创新边界 |
|---|---|---|
| **`czl0325/football_frontend`**（GitHub 开源前端项目） | 借鉴其面向国内彩民展示“历史同赔胜平负分布”与直观概率条的交互呈现思路（未复制其任何代码或第三方商业赔率源）。 | **100% 自研体彩同源五年库与核密度收缩算法**（`backend/history_db.py`、`backend/fusion.py`）：直接采集体彩官方近 5 年 21,651 场数据，自创按去水概率欧氏距离、同让球线、同单关属性、同联赛及 900 天指数半衰期加权的三层同赔检索，并引入 Kish 有效样本量 $\kappa=120$ 贝叶斯收缩防小样本误导。 |
| **Dixon & Coles (1997)** *Modelling Association Football Scores and Inefficiencies in the Football Betting Market* | 借鉴低比分相关性修正参数 $\rho$（修正 `0:0, 1:0, 0:1, 1:1` 独立泊松偏差）与时间衰减攻防强度思想。 | 自研融合体彩五玩法（`HAD/HHAD/TTG/CRS/HAFU`）市场隐含期望进球、近 10 场统计进失球及五年因果 Elo 战力的混合评分矩阵（`backend/quant_engine.py`），并基于 8,123 场滚动时间序列寻优确定四源动态容量权重。 |
| **中国竞彩网移动端计算器 (`m.sporttery.cn/mjc/jsq/zqspf/`)** | 对标其移动端胜平负/让球双行赔率排布、M串N 自由过关组合规则与单注 2 元奖金计算交互习惯。 | 自研模拟选单期望值（EV）与联合命中/落空风险实时评估器（`backend/optimizer.py`）、五维基本面球探看板（`backend/enrichment.py`）、赛前锁定防追改账本（`backend/observatory.py`）与隔离式个人手工实账（`backend/personal.py`）。 |
| **`martineastwood/penaltyblog`**（MIT License）与 **Karlis & Ntzoufras (2003)** 二元泊松文献 | 借鉴二元泊松（Bivariate Poisson, $(X,Y)\sim\text{BVP}(\lambda_1,\lambda_2,\lambda_3)$）通过共享协方差项 $\lambda_3$ 刻画主客双方互有进球（BTTS）及紧凑一球分差（`2:1 / 1:1`）的数学原理。*（注：经合规核查，R 语言同类包 `opisthokonta/goalmodel` 为 GPL-3.0 协议，已严格规避，不引用其任何代码。）* | **v4.0 自研「让平/一球卡盘」多源校准引擎**：发现传统幂次去水（Power Devig）在竞彩三项让球（`HHAD`）中将高赔「让平」系统性压低 4~5 个百分点；自研混合比例去水 + 五年同赔同让球线核密度实证分布 + 攻防漏球触发 $\lambda_3$ 的二元泊松矩阵，在 `VALID` 样本外集上将 `HHAD` Brier 误差显著降低 `0.00449`。 |
| **`omerzzeybek9/Match-Result-Prediction`**（MIT License）与阵容可用性研究 | 借鉴将赛前伤停文本转化为基于“出场/首发密度（Appearance & Starter Share）”与位置重要性（门将/中轴线）的连续战力折损特征思路。 | **v4.0 自研体彩同源「真主力 vs 纸面零出场老伤号」去重加权模型**：直接基于体彩官方 `getInjurySuspensionV1` 的 `startedMatchCnt` / `appearanceCnt` 与积分榜已赛轮次动态计算首发占比，自动合并同名伤+停重复项、剔除 0 首发老伤号（实测过滤约 25.4% 噪音），并量化一号门将及核心主力缺阵不对称差值。 |
