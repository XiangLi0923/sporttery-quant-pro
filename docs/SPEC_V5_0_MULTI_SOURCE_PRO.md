# SPEC_V5_0_MULTI_SOURCE_PRO — v5.0 多源外盘情报 + 临场核验 + xG + 以小博大配单器规格书

- **版本**：`v5.0.0` (`M5.0-EXTERNAL-INTEL-AND-BUILDER`)
- **状态**：FROZEN（负责人已明确批准“四个方向全要，由架构师决定内置逻辑顺序和权重”）
- **目标**：在不破坏 5 年 20,576 场体彩因果底座与封存评估集的前提下，引入 4 大高实战价值维度并按严格因果门控与有界权重落地。

---

## 1. 五层内置执行顺序（Pipeline Order）

1. **Layer 1 · 多源赛前情报采集 (`backend/external_intel.py`)**
   - **数据源（0 元无 Key 即用 + 可选增强）**：
     - **ESPN Soccer Public JSON API**（覆盖 `eng.1/eng.2/ita.1/esp.1/ger.1/fra.1/fra.2/por.1/ned.1/aus.1/usa.1/uefa.champions/uefa.europa`）：提供外盘实时赔率（欧赔 3-way Moneyline + 亚洲让球 Spread + 大小球 O/U 水位）、赛前 ≤75 分钟官方 11 人首发与阵型（`rosters`）、球场城市（`venue`）、以及近 5 场完赛技术统计（`totalShots/shotsOnTarget/blockedShots/penaltyKickShots`）。
     - **可选 `THE_ODDS_API_KEY` 适配器**：检测到环境变量 `THE_ODDS_API_KEY` 时，自动拉取 Pinnacle / Bet365 多家外盘共识并优先使用 Pinnacle 去水锚。
     - **Open-Meteo Free Forecast API**：按球场坐标拉取开球整点气温、降水量（`mm/h`）、风速（`km/h`），带本地坐标与天气缓存。
     - **本地 5 年库 + ESPN `lastFiveGames` 赛程疲劳引擎**：精确计算主客队距上一场休息天数（`rest_days`）、休息差（`rest_diff`）与近 14 天赛程场次。
   - **离线/测试隔离铁律**：当 `allow_network=False` 或 `client` 非真实 `SportteryClient` 时，禁止任何外部网络请求，保证所有离线单测与封存回测 100% 确定性。

2. **Layer 2 · 有界门控融合权重 (`backend/fusion.py`)**
   - **防过拟合铁律**：无外源数据时 100% 退化为 `v4.3.0` 原概率（封存文件 `study-20261225/*` 字节零漂移）。
   - **胜平负 (`HAD`) 权重矩阵**：
     - 体彩 5 年因果底座 `p_base`（市场锚 80% / 同赔 8% / 5年战力 8% / 盘口近况 4%）占 `1 - w_ext`；
     - 外盘去水共识 `p_ext_had` 权重 **`w_ext = 0.16`**（有 Pinnacle 升级至 **`0.22`**）；
     - 疲劳度与 `s-xG` 射门质量运气差做**有界微调（单项上限 `±0.020`，总上限 `±0.030`）**；
     - 跨市场错价指标 `clv_edge[k] = p_ext_had[k] * sporttery_odds[k] - 1.0` 完整输出供选单与高亮。
   - **总进球期望 (`μ_total`) 四维共振权重矩阵（专攻王牌 TTG）**：
     - 体彩盘 + 泊松底座 `μ_base`：**`65%`**
     - 外盘大小球 O/U 隐含总进球均值 `μ_ext_ou`：**`25%`**（缺失时自动回流至 `μ_base`）
     - 两队近 5 场 `s-xG / s-xGA` 射门质量均值 `μ_xg`：**`10%`**（缺失时自动回流至 `μ_base`）
     - 乘以 **球场天气系数 `weather_goal_mult`**：正常 `1.00`、中雨/中风 `0.95`、大雨(≥4mm/h)或强风(≥35km/h) `0.90`。

3. **Layer 3 · 避雷雷达与立场判决联动 (`backend/trap_radar.py` & `backend/verdict.py`)**
   - **外盘看淡背离**：体彩热门方外盘去水胜率比体彩低 `>= 3.5%` → `trap_score += 12`（`外盘看淡`）。
   - **一周双赛疲劳**：热门方休息 `<= 3` 天且比对手少休 `>= 3` 天 → `trap_score += 10`（`魔鬼赛程疲劳`）。
   - **伪强队 xG 泡沫**：热门方近 5 场实际进球比 `s-xG` 虚高 `>= +2.5` 球且 `s-xG` 净胜球 `< 0` → `trap_score += 10`（`射门质量虚高`）。
   - **外盘正错价增益**：满足 `clv_edge >= +0.015` 且非高危雷区 → 标注 `外盘错价支撑`。

4. **Layer 4 · 「以小博大智能配单器」 (`backend/parlay_builder.py` & `backend/optimizer.py`)**
   - `optimizer.py` 扩展官方容错过关：`5x6`（4/5 串，错 1 关仍中）、`6x7`（5/6 串，错 1 关仍中）。
   - 严格风控过滤：
     1. 自动剔除赔率 `< 1.25` 的极低性价比超低赔胆；
     2. 严禁收入 `FADE_UPSET` 热门正路与 `PAUSED` 暂停场次；
     3. 自动过滤触发「一球卡盘」警报（让平 `>= 25.5%` 且胜率落差 `>= 18%`）的让胜/让负；
     4. 自动生成 3 档可一键装入的实战组合：**稳健 5 串 1（8元双核 / 2元纯单）**、**冲奖 6 串 1（8元双核 / 2元纯单）**、**容错 4 串 5 / 5 串 6（10~12元错1关保底）**。

5. **Layer 5 · 极简前端展示与云端热同步 (`static/daily.js`, `backend/relay.py`)**
   - 严守 Night Stadium 视觉体系与首页零黑话契约（`#tab-plans` 禁止英文算法术语）。
   - 外源情报摘要通过 `relay.publish()` 随快照热同步至 Render 云端，云端零外网依赖秒开。

---

## 2. 验收标准（Definition of Done）
1. 新增 `research/test_v50_external_intel.py` 覆盖外盘去水、大小球反推 `λ`、s-xG 公式、疲劳度、天气折损、有界权重退化、容错 5x6/6x7、以小博大配单器风控。
2. 全部历史单元测试（含 86+ 现有测试 + v5.0 新测试）100% 通过，`study-20261225/` 31 份封存文件 SHA-256 零变动。
3. 本机实盘拉取当前在售赛程，实测匹配到外盘赔率 + 天气 + 疲劳度 + s-xG + 临场首发（近开球场次），并在 Playwright Edge 无头浏览器 `1366×900` 与 `390×844` 全视图零报错零溢出。
4. 本地 `127.0.0.1:5058` 与 Render 云端同步上线 `v5.0.0`。
