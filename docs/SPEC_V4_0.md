# SPEC_V4_0 · 竞足猜选器 v4.0 实战化算法与极简交互冻结契约

- **文档状态**：`FROZEN_FOR_IMPLEMENTATION`（由 Antigravity 基于 20,194 场五年库实证测算冻结，供 Codex 按契约编码与回测验收）
- **基线版本**：`v3.0.1`（Git `35a60c5`） → **目标版本**：`v4.0.0`
- **最高准则**：严格遵循根目录 `工作规范.md` 与 `AGENTS.md`（数据诚实、严禁穿越、写验分离、两轮止损熔断、封存集零篡改）。

---

## 一、v4.0 核心立项背景与实证发现（为什么 v3.0 还是“小玩具”）

基于负责人 2026-12-26 实战反馈及对本地 **20,194 场五年历史完赛库（`< 2026-11-23`）** 与 **27 场当日五维实盘数据** 的实证扫描，确认 `v3.0` 存在三大已被数据证实的系统性缺陷：

1. **缺陷 1 · 伤停噪音高达 25.4% 且未入模区分核心主力**：
   - 当日 27 场比赛共 213 条官方伤停记录中，**54 条（25.4%）为 `0首发且出场<=2` 的长期老伤号/板凳透明人**（如赫尔城 10 伤中有 5 人为 0 首发老伤号），另有同球员同时挂 `injuryFlag=1` 与 `suspensionFlag=1` 导致的重复计数（如利物浦 `R. Araújo` 被计 2 次）；
   - 同时，**全勤主力一号门将停赛/伤停**（如今日布伦特 `凯莱赫 16场/16发 停赛`、德比郡 `Zetterström 18场/18发 伤停`）与**全勤中场核心停赛**（如利兹联队长 `安帕杜 16场/16发 停赛` 领衔 4 主力缺阵）在 `v3.0` 中完全未被识别和量化。
2. **缺陷 2 · 三项让球（`HHAD`）中的「让平（恰好赢 1 球）」被系统性低估 4~5 个百分点**：
   - 五年库 `12,655` 场主让一球（`-1`）完赛样本中，**`让平`（主队恰好净胜 1 球，其中 `1:0` 占 11.1%、`2:1` 占 10.1%）实证打出率为 `24.9%`**；`6,531` 场客让一球（`+1`）中 `让平` 实证打出率为 **`24.5%`**；近期 `DEV`（200 场）与 `VALID`（77 场）中 `让平` 实际打出率更达 **`27.0%` 与 `26.0%`**。
   - 但 `v3.0` 对 `HHAD` 沿用了惩罚高赔项的幂次去水（`power_devig`）叠加独立泊松（50/50 混合），将 `@3.40~3.85` 的「让平」统一压低至 **`22.0%`**！
   - **实证预验证**：将 `HHAD` 市场锚改为反长赔惩罚的混合比例去水，并接入**五年同赔同让球线 `HHAD` 核密度实证分布**与**二元泊松（Karlis-Ntzoufras Bivariate Poisson $\lambda_3$）共享进攻协方差**后，在不动任何未来数据的前提下，`DEV` 11点集 `HHAD` Brier 从 `0.64335` 降至 **`0.64072`（`-0.00263`）**，`VALID` 样本外集 `HHAD` Brier 从 `0.64531` 降至 **`0.64113`（`-0.00418`，较原始 Power 市场 `-0.00449`）**！
3. **缺陷 3 · 竞彩低赔豪门存在显著“大热抽水挤压”（无脑推 `1.30~1.55` 正路长期必亏）**：
   - 五年库中 **5,019 场主胜 `<=1.55` 的重热强队**，市场去水隐含胜率均值高达 **`71.4%`**，但五年真实打出胜率仅为 **`66.5%`**（冷平 `20.7%` + 冷负 `12.8%` = **33.5% 不胜**，另有 **26.1% 恰好只赢 1 球**）；**1,973 场客胜 `<=1.55` 的客场强队**，市场去水均值 **`70.3%`**，真实胜率仅 **`66.8%`**（33.2% 不胜，27.5% 恰好赢 1 球）。
   - 因此，产品绝不能只会无脑主推低赔大热，必须上线 **「💣 豪门低赔暗雷雷达」** 与适配真实彩民习惯的 **「小注高倍容错 / 让球卡盘博弈」** 辅助能力。

---

## 二、模块级数据契约与数学公式规范（P0-1 ~ P0-3）

### 2.1 `P0-1` 真主力 vs 纸面老伤号去重与战力折损引擎

#### （1）新增/升级模块
- 新增纯函数模块 `backend/injury_impact.py`（零外部网络依赖，输入 `detail` 与 `tables`，输出结构化伤停拆解与有界期望进球修正系数），并在 `backend/enrichment.py` 的 `build_fundamentals_view()` 与 `backend/observatory.py` 的实时观测链路中调用。
- **历史回放防污染红线**：历史回测集（`study-20261225/{dev,valid,test}` 及五年滚动集）无历史时点伤停快照，此时 `injury_impact.available = False`，折损系数恒为 `0.0`，**严禁改动任何已封存预测文件**。

#### （2）同名去重与球队已赛轮次分母
1. **去重键**：对同一队 `injuriesAndSuspensionsList`，按 `(name.strip().casefold(), str(no).strip())` 合并重复记录；若任一条含 `"停赛"` 且另一条含 `"伤停"`，合并后 `kind = "伤停+停赛"`，`apps = max(apps)`，`starts = max(starts)`。
2. **动态轮次分母 `team_played`**：
   $$T_{\text{played}} = \max\Big(\text{standings.played},\ \max_{p \in \text{team}}(p.\text{apps}),\ 6\Big)$$
   （完美兼容刚踢 6 轮的澳超与已踢 23 轮的英冠，杜绝写死固定场次阈值！）

#### （3）三档球员分级与单人折损权重 $w_p$
对每名去重后伤停球员 $p$（出场 $a_p$，首发 $s_p$）：
- **档位 C · `ghost`（纸面长期老伤号 / 零首发边缘人）**：当 $s_p = 0$ 且 $a_p \le 2$ 时，归入 `ghost_list`，**战力折损权重 $w_p = 0.0$**。
- **档位 A · `core`（核心主力）**：当首发率 $r_s = \min(1.0, s_p / T_{\text{played}}) \ge 0.50$（或 $s_p \ge 8$）时，归入 `core_list`。
- **档位 B · `rotation`（常规轮换）**：其余有实战出场球员，归入 `rotation_list`。

单人有效折损分（仅对 `core` 与 `rotation` 计算）：
$$u_p = \min\left(1.0,\ \frac{s_p}{T_{\text{played}}}\right) + 0.25 \cdot \min\left(1.0,\ \frac{\max(0, a_p - s_p)}{T_{\text{played}}}\right)$$
$$m_{\text{pos}}(p) = \begin{cases} 1.40, & \text{位置含“门”或 GK 且 } r_s \ge 0.50 \text{（一号主力门将缺阵标记 } \texttt{key\_gk\_out=True}\text{）} \\ 1.15, & \text{位置含“前锋”或“中场”} \\ 1.08, & \text{其他位置（后卫等）} \end{cases}$$
$$m_{\text{kind}}(p) = \begin{cases} 1.08, & \text{含“停赛”（100\% 确定缺席，无临场火线复出可能）} \\ 1.00, & \text{仅“伤停”} \end{cases}$$
$$w_p = u_p \cdot m_{\text{pos}}(p) \cdot m_{\text{kind}}(p)$$

#### （4）球队总折损与有界期望进球微调契约
- 主队真实主力折损指数 $L_H = \sum_{p \in H} w_p$，客队真实主力折损指数 $L_A = \sum_{p \in A} w_p$。
- **净伤停利好差（正值利好主队，负值利好客队）**：
  $$\Delta_{\text{inj}} = \text{clip}(L_A - L_H,\ -4.0,\ +4.0)$$
- **对实时赛前融合概率与期望进球的审慎有界微调（保守上限，防过拟合）**：
  - 市场赔率通常已部分反映早已知晓的伤停，因此**严禁大幅篡改概率**；仅作为残差微调作用在融合期望进球 $(\lambda_H, \lambda_A)$ 上（单侧最多调整 $\pm 6\%$）：
    $$\lambda_H' = \lambda_H \cdot \exp(0.014 \cdot \Delta_{\text{inj}}), \quad \lambda_A' = \lambda_A \cdot \exp(-0.014 \cdot \Delta_{\text{inj}})$$
    （若某队 `key_gk_out == True`，对手期望进球额外乘以 $1.025$，总调整幅度硬截断在 $[0.93, 1.07]$ 内，且对最终 `HAD` 首选概率偏移硬限制在 $\pm 3.5$ 个百分点以内，可通过配置项 `w_starter_inj` 调节，默认开启审慎档）。
- **输出 JSON 契约（挂载于 `m["fundamentals"]["injuries"]`）**：
  ```json
  {
    "home": [...],
    "away": [...],
    "total_raw": 17,
    "total_effective": 9,
    "ghost_filtered": 8,
    "home_summary": {"core": [...], "rotation": [...], "ghost_count": 5, "impact_score": 3.12, "key_gk_out": false, "team_played": 16},
    "away_summary": {"core": [...], "rotation": [...], "ghost_count": 3, "impact_score": 2.45, "key_gk_out": false, "team_played": 16},
    "net_home_advantage": -0.67,
    "headline": "赫尔城剔除5名0首发老伤号（实缺3主力） · 利物浦主力后卫R. Araújo停赛"
  }
  ```

---

### 2.2 `P0-2` 比分结构、BTTS（双方进球）与「让平/一球卡盘」多源校准契约

#### （1）五年同赔引擎升级（`backend/history_db.py` & `backend/relay.py`）
1. 在 `relay.COLUMNS` 中补齐 `ht_home`、`ht_away` 两列（同步重新生成 `study-20261225/bootstrap-5y.gz`，确保体积仍 `< 1.1 MB` 且兼容 `install_history` 校验），使云端与本机五年库 100% 具备半场+全场比分。
2. 在 `history_db.query_same_odds()` 中（严格保持 `match_date < before_date` 二分截断！），对匹配到的历史同赔样本新增统计并返回：
   - **`hhad_same_line`**（仅在 `goal_line != 0` 且历史 `m_gl == goal_line` 的同让球线子集上按相同核权重 `w` 计算）：
     - `n`: 同赔且同让球线样本数
     - `n_eff`: Kish 有效样本量
     - `raw_probs`: `{"H": p_hh_h, "D": p_hh_d, "A": p_hh_a}`（即历史实证 **让胜率 / 让平率 / 让负率**！）
     - `shrunk_probs`: 向输入 `HHAD` 基准按 $\kappa_{\text{hhad}} = 80$ 收缩后的概率
   - **`score_structure`**：
     - `btts_rate`: 历史同赔双方均进球（`ft_home > 0 and ft_away > 0`）加权占比
     - `one_goal_fav_win_rate`: 强队恰好净胜 1 球（`1:0, 2:1, 3:2...`）加权占比
     - `top_hafu`: 历史同赔最常见前 3 项半全场（如 `[("平胜", 0.21), ("胜胜", 0.28), ("平平", 0.14)]`）

#### （2）Karlis-Ntzoufras 二元泊松 + Dixon-Coles 混合比分矩阵（`backend/quant_engine.py`）
新增函数 `build_bvp_dc_score_matrix(lam_h, lam_a, lam3=0.08, rho=-0.07, max_goals=8)`：
- 当两队存在高互有进球倾向（开放对攻/攻强守漏特征：由 `getMatchFeatureV1` 近 10 场 `home_ga`、`away_gf` 与五年同赔 `btts_rate` 共同决定）：
  $$\lambda_3 = \text{clip}\Big(0.05 + 0.06 \cdot (\text{btts\_index} - 0.50),\ 0.02,\ 0.16\Big), \quad \text{且 } \lambda_3 \le 0.35 \min(\lambda_H, \lambda_A)$$
  其中 $\lambda_1 = \lambda_H - \lambda_3,\ \lambda_2 = \lambda_A - \lambda_3$，联合概率由 Karlis & Ntzoufras (2003) 递推或组合公式计算后叠加低比分角落修正 $\rho$ 并严格归一化 $\sum_{i,j} P(i,j) = 1$。
- 该矩阵自然抬升开放球路下 `1:1`、`2:1`、`1:2`、`2:2` 的概率密度，避免独立泊松对 `2:1` 卡盘球的低估。

#### （3）`HHAD`（三项让球）去水修正与多源融合公式（`backend/fusion.py`）
1. **`HHAD` 市场基准去水**：针对 `HHAD` 池不再使用单纯压制高赔让平的 `power_devig`，改为混合比例去水：
   $$P_{\text{mkt\_hhad}} = 0.75 \cdot P_{\text{mult\_devig}}(\text{odds}_{\text{HHAD}}) + 0.25 \cdot P_{\text{power\_devig}}(\text{odds}_{\text{HHAD}})$$
2. **`HHAD` 三源动态权重融合**：
   - 市场让球锚定基础容量：`0.72`
   - 五年同赔同让球线实证容量：$0.18 \cdot \frac{N_{\text{eff,hhad}}}{N_{\text{eff,hhad}} + 80}$（样本不足自动回流市场让球锚！）
   - 二元泊松比分矩阵容量：`0.10`
3. **硬性回测准入门槛（Acceptance Gate）**：
   - Codex 须编写离线验证脚本（不触碰封存 `*.locked.json`！），验证升级后 `v4.0` 在 `study_dev_11`（200场）与样本外 `study_valid_11`（77场）上：**`HAD` Brier 不劣化（变化 $\le +0.0002$），且 `HHAD` Brier 与 `让平` 校准误差（ECE）必须优于 `v3.0` 与原始 `PowerMarket`**！若任一指标劣化，触发契约回调，严禁强行上线。

---

### 2.3 `P0-3` 「💣 豪门低赔暗雷雷达」与实战风格化极简面板契约

#### （1）豪门低赔暗雷检测器（`backend/trap_radar.py` 或集成于 `backend/daily.py`）
对任意在售比赛，当市场胜平负最低赔率 $O_{\min} \le 1.68$（定义该最低赔方向为热门方 `fav_side` $\in \{\text{H}, \text{A}\}$）时，逐项扫描以下 **5 类客观暗雷信号**：

1. **`同赔冷门偏差`（+28 分）**：五年同赔实证热门胜率比当前市场去水胜率低 $\ge 2.0$ 个百分点（且同赔匹配 $\ge 30$ 场）；
2. **`一球卡盘高发`（+22 分）**：五年同赔同让球线 `让平` 率 $\ge 25.5\%$（或模型 `让平` 率 $\ge 24.5\%$），提示“极易赢 1 球输盘（卡 `2:1 / 1:0`）”；
3. **`真主力伤停吃亏 / 一门缺阵`（+25 ~ 35 分）**：热门方 `key_gk_out == True`（+30 分）或热门方真主力伤停指数比对手高 $\ge 1.0$（+25 分）；
4. **`客场攻坚遇主场硬骨头`（+22 分）**：热门方为客队（`fav_side == 'A'`），且主队同主客近 10 场不败率 $\ge 65\%$ 或主客历史交锋主队不败率 $\ge 65\%$（样本 $\ge 3$ 场，如赫尔城主场对利物浦 `3胜1平0负`！）；
5. **`五年战力倒挂或虚高`（+25 分）**：五年因果 Elo 热门方领先不足 `+75` 分甚至倒挂（或近 10 场场均失球 $\ge 1.8$ 球）。

- **暗雷分级**：
  - `trap_score >= 45` → **`HIGH`（💣 高危暗雷 · 忌重注单胜，宜防冷平/让球受让/一球让平）**
  - `25 <= trap_score < 45` → **`MEDIUM`（⚠️ 轻度暗雷 · 谨防赢球输盘）**
  - `trap_score < 25` → **`LOW`（✅ 基本面吻合）**
- **联动主判断过滤**：在 `daily-2` / `v4.0` 首页焦点推荐与“稳健双核 2串1”中，若某场被标为 **`HIGH` 高危暗雷**，必须在卡片显著弹出暗雷原因，或在稳健组合中自动降权优先选择无暗雷场次！

#### （2）适配实战买法的三档模拟方案升级（`decision.weekend_combos`）
将首页三张组合参考卡升级为真正懂球的三类战术卡（每张卡继续强制展示**全中概率、未中落空风险、理论 EV 与模拟非稳赚红线**，支持一键载入模拟选单）：
1. **`🛡️ 排雷稳胆 · 2串1`**：剔除 `HIGH` 高危暗雷与一门停赛场次后的最高胜率双核锚点；
2. **`⚖️ 让球/卡盘价值 · 2串1`**：基于 `v4.0` 校准后 `HHAD` 概率，精选受让不败（`(+1)让胜 / (-1)让负`）或高性价比让胜/一球卡盘项，专门抓取胜平负之外的盘口价值；
3. **`🎯 小注高倍博弈 · 3串1 / 3串4 容错参考`**：专门适配负责人“10元小注搏高赔”风格，从存在暗雷的热门冷平、高 `BTTS` 一球 `让平`（如 `2:1` 球路）及真主力伤停大差值场次中精选 3 场中高赔博弈点，同时给出 `3串1（6元3倍/2元1倍）` 与 `3串4（含3注2串1容错防错1场）` 的模拟命中率对比！

---

## 三、UI 极简化与足球实战信息降噪契约（前端规范）

遵循负责人“板块简洁一些、不要像小玩具、一眼看懂真信息”的要求：
1. **保持三大主板块极简导航**（`⚽ 今日精选` · `🎯 模拟选单` · `📊 五年实力` + 右侧紧凑工具入口），严禁增加新顶栏 Tab。
2. **首页新增紧凑「💣 今日大热排雷榜」条带**（仅当在售盘口存在 `MEDIUM/HIGH` 暗雷热门场次时显示，最多展示前 3 场高热暗雷，如：`周六016 利物浦@1.37 [客场交锋0胜1平3负+中卫停赛 → 防冷平/让胜]`、`周六007 布伦特@1.49 [全勤一门凯莱赫停赛 → 让负慎防丢球卡1球]`），直击彩民最需要的排雷痛点！
3. **球探详情面板（`#detail`）伤停区重构为「去伪存真三色视图」**：
   - 🔴 **核心主力缺阵**：醒目展示 `球员名 · 位置 · 首发 X/Y轮 (占比%) · 停赛/伤停`（一号门将加 `🧤一门` 高亮标）；
   - 🟡 **常规轮换缺阵**：紧凑胶囊展示；
   - ⚪ **已自动过滤纸面老伤号**：底部一行灰字折叠 `已自动剔除 X 名本季 0 首发长期老伤号（点击可展开核对名单）`，彻底消除纸面伤停数量误导！
4. **新增「让球与一球卡盘（让平）五年同赔透视」小表**：当比赛开出 `-1 / +1` 让球时，在详情页直接并列展示 **五年同赔同让球线实证：让胜 X% · 让平(恰好赢1球) Y% · 让负 Z% · 双方进球率(BTTS) W%**，让“博 2:1 让平”有坚实的五年体彩大数据支撑！
5. **自动化测试兼容契约**：保留现有 DOM 关键 ID（`#daily`、`#weekendCombos`、`#fixtures`、`#detail`、`#futureStats`、`#score`、`#slipLegs`、`#slipMetrics`），确保桌面 `1366x900` 与手机 `390x844` 全标签页 `scrollWidth <= 392px` 零横向溢出、全文零 `undefined / NaN`。

---

## 四、`P1-1` 云端免开电脑全自动采集预案（含 2 轮熔断止损规则）

- **目标**：解决 Render 新加坡节点直连体彩受限、午间新开盘（如 13 场扩至 26 场）需本机运行同步的痛点。
- **Plan A（优先轻量验证，限 2 轮以内）**：
  - 设计标准化无状态单次同步入口 `python -B -m backend.cloud_cron_sync`（读取环境变量 `SQ_RELAY_PRIVATE_KEY` 与 `SQ_RELAY_DEST`，单次拉取体彩 5 接口并签名推送到 Render `/api/research-sync`，耗时 `< 20s`，不碰任何账本）。
  - 配套可选 `.github/workflows/sporttery-sync.yml` 模板（默认手动 `workflow_dispatch` + 比赛日每 30 分钟 cron，仅在仓库配置了 `SQ_RELAY_PRIVATE_KEY` Secret 时执行，未配置时 0 秒安全跳过，绝不报错发骚扰邮件！）。
- **两轮止损熔断 → Plan B**：
  - 若 GitHub Actions 海外 Runner 同样被体彩源站限流（测试 **不超过 2 次**！），**严禁继续折腾代理或外部爬虫**，立即切换 **Plan B**：提供一键注册 Windows 任务计划脚本 `scripts/install_auto_sync_task.ps1`（电脑开机后台静默每 20 分钟运行一次无窗口 `cloud_cron_sync`，无需保持黑框窗口常开；未来若负责人有国内轻量云/腾讯云函数 SCF，直接运行同一 `cloud_cron_sync` 脚本即可 24 小时免开电脑）。

---

## 五、Codex 工程落地与交接验收清单（Definition of Done）

Codex 接棒执行本契约时，须按以下顺序完成并交由 Antigravity 红队验收：

1. **Step 1（数据与伤停模块）**：实现 `backend/injury_impact.py`，更新 `backend/enrichment.py`、`backend/relay.py`（补齐 `ht_home, ht_away` 列并刷新 `bootstrap-5y.gz` 与 `bootstrap-live.json.gz`）。
2. **Step 2（让球/二元泊松与五年同赔 `HHAD` 校准 + 样本外验证）**：升级 `backend/history_db.py`、`backend/quant_engine.py`、`backend/fusion.py`，运行离线回测对比脚本并输出 `reports/v4_hhad_validation.json`（确认 `DEV` 与 `VALID` 上 `HHAD` Brier 显著下降且 `HAD` 不劣化，封存集 SHA-256 一字未动）。
3. **Step 3（豪门暗雷雷达与前端极简呈现 + `P1-1` 无窗口同步脚本）**：实现暗雷评分与三档实战模拟组合，更新 `static/daily.js`、`static/research.js`、`static/styles.css` 及 `backend/cloud_cron_sync.py`。
4. **Step 4（全套自动化测试与干净交接）**：
   - 新增 `v4.0` 专项单元测试（伤停同名去重、0 首发老伤号剔除、跨轮次首发率归一化、同赔 `HHAD` 严格时间截断防穿越、暗雷触发阈值）；
   - 跑通 `python -W default -B -m unittest research.test_workbench research.test_relay`、`python -B -m research.ui_ledger`、`node research/browser.cjs`（确认 390px 零溢出）；
   - 更新 `project_state.json`、`docs/HANDOFF_LEDGER.md`、`CHANGELOG.md`（`v4.0.0`），保持 `git status` 干净（**注意：遵守《工作规范.md》第 6 条，本地 commit 完成后先由 Antigravity 红队审查并报负责人批准后，再执行 `git push` 上线 Render！**）。
