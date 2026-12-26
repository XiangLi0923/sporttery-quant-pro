# SPEC_V4_1_SIMPLE_UI · 前台极简结论与后台统一收纳重构契约（v4.1.0）

- **文档状态**：`FROZEN_FOR_IMPLEMENTATION`（负责人于 `2026-12-26T19:08+08:00` 明确批示「是的，A」批准冻结，交由 Codex 执行工程开发，完成后由 Antigravity 独立红队验收）
- **基线版本**：`v4.0.0`（Git HEAD `46ab4e6`） → **目标版本**：`v4.1.0`
- **架构总原则**：「**首页只给大白话结论与全五玩法推测，术语、证据、同赔大表与回测调参全部收进统一后台**」——后端 `v4.0.0` 核心量化引擎与封存数据 **零改动、零削弱**，前端信息层级彻底做减法。

---

## 一、硬性范围边界（Scope & Non-Goals）

1. **后端算法与封存集 100% 零改动**：
   - **严禁修改** `backend/` 下任何概率融合公式、动态权重、伤停折损系数、暗雷评分阈值或 SQLite 表结构（所需全部五玩法概率 `m.analysis.pools.{HAD,HHAD,TTG,CRS,HAFU}`、暗雷 `m.trap`、主力伤停 `m.fundamentals.injuries`、同赔同线 `m.fusion.same_odds_detail` 均已在现有 `/api/dashboard` 返回载荷中完整就绪）。
   - **严禁触碰** `study-20261225/` 下全部 19 份受保护文件（含 `{dev,valid,test}.{locked,manifest,score}.json`、`daily-v1-*.json`、`decision-prior-v1.json` 及 `weekend-benchmark-20261226T1228.json`）。
2. **仅重构前端视图层与端到端 UI 验收脚本**：
   - 允许修改范围：`static/index.html`、`static/daily.js`、`static/research.js`、`static/app.js`、`static/styles.css`、`static/sw.js`（缓存名升为 `sporttery-pitch-v4.1.0`），以及前端自动化验收脚本 `research/browser.cjs`、`research/ledger.cjs` 与交接账本文件。
   - 不引入任何外部前端框架、CDN 资源或第三方 npm 依赖（保持纯原生 HTML/CSS/JS 与 PWA 离线缓存兼容）。

---

## 二、顶栏导航与三大板块架构（Information Architecture）

### 1. 顶栏主导航（`#mainNav`）严格收敛为 3 个入口
彻底取消顶栏原本的 6 个按钮与分隔线堆砌，`#mainNav` 仅保留 **3 个主导航按钮**（右侧保留 `#btnInstallApp`「📲 手机App」与 `#btnRefresh`「刷新赛程」，品牌角标 `.badge-pro` 更新为 `v4.1.0`）：

1. **`⚽ 今日方案`**（`data-tab="plans"`，默认激活首页 · 零算法黑话）
2. **`🎯 模拟选单`**（`data-tab="calculator"`，对标 `m.sporttery.cn` 全五玩法自由混合过关计算器）
3. **`🗄️ 数据与后台`**（`data-tab="backoffice"`，统一收纳所有证据核验、五源概率、五年同赔大表、历史回测、模型调参与账本）

### 2. 统一路由函数 `openTab(target)` 契约
为保证跨板块跳转与自动化测试清晰可靠，前端统一实现 `openTab(target)`：
- 当 `target` 为 `"plans"` 或 `"calculator"` 时：切换对应顶层 `.tab-panel.active` 并高亮 `#mainNav` 按钮；
- 当 `target` 为 `"backoffice"` 时：激活 `#tab-backoffice` 并保持当前后台子页签（默认激活 `scout`「单场证据与深度数据」）；
- 当 `target` 为后台内部 5 个子页签之一（`"scout" | "backtest" | "ledger" | "settings" | "personal"`）时：**自动先激活顶层 `#tab-backoffice`（高亮 `#mainNav [data-tab="backoffice"]`），再切换 `#backofficeNav` 内对应子面板 `.sub-panel.active`**，并按需触发 `loadReport(); loadArchive();`（`backtest`）、`loadLedger()`（`ledger`）或 `loadPersonal()`（`personal`）。

---

## 三、`⚽ 今日方案`（`#tab-plans` 极简首页）详细规范

### 1. 首页术语禁令（Zero-Jargon Gate）
- 首页（`#tab-plans` 可见文本 `innerText`）**严禁出现**以下后台学术/工程术语：
  `N_eff`、`κ=`、`Elo`、`Brier`、`Log Loss`、`ECE`、`getMatchCalculatorV1`、`getFixedBonusV1`、`getMatchFeatureV1`、`getMatchTablesV1`、`getInjurySuspensionV1`、`首次记录`、`旧版验证集`、`动态权重`、`保本需`、`undefined`、`NaN`。
- **风控诚实披露大白话化（严格遵守《工作规范.md》第 1 条）**：
  - 不使用生硬英文缩写（如单独裸写 `EV` 或 `N_eff`），统一用彩民一眼能懂的中文直白披露：**`预计命中率 XX.X%`、`落空风险 YY.Y%`、`含体彩抽水预期回报 ±Z.Z%`**，并保留醒目的非必中风险提示（`不存在100%稳赚或必中方案，仅供赛前模拟参考`）。
- **顶部栏与同步横幅降噪**：
  - 正常在线/同步成功状态下，长串技术同步横幅 `#syncNotice` **移入 `🗄️ 数据与后台` 顶部展示**，首页仅在标题旁清爽显示 `比赛日期` 下拉框（`#day`，默认选中首个有效销售日，保留 `全部销售日` 选项）与简短更新时间（`#lastUpdateText`，如 `最近更新 12-26 15:34`）。
  - 仅当 `meta.status === "离线"` 或存在异常 `meta.reason` 时，才在首页顶部弹出简明中文离线/异常提醒。

### 2. 模块一：`🎯 一、本日精选推荐`（`#daily` + `#weekendCombos`）
- **（A）当日单场重点方向（`#daily`）**：
  - 若所选销售日存在达标单场主推（`group.pick`）：
    - 单卡清爽展示：**场次/联赛/开赛时间**（支持单关时标 `单关`） + **推荐结论与赔率**（如 `阿森纳 客胜 @1.29`） + **`预计胜率 XX% · 落空风险 YY% · 含抽水预期回报 ±Z.Z%`**；
    - **一句大白话理由**：由既有特征自动拼装（如两队积分排名对比、核心主力伤停摘要 `inj.headline`、五年历史同赔胜率 `体彩历史同赔 N 场胜率 XX%`［仅在 `cohorts.all.n >= 25` 时展示，不显示置信区间括号与 `N_eff`］）；若该场同时触发 `HIGH` 暗雷则醒目红字警示；
    - 提供两个简洁按钮：**`带入模拟选单 →`**（一键将该单场选入计算器）与 **`后台依据 ↗`**（`data-focus="${x.id}"`，跳转后台查看完整球探证据）。
  - 若当日无满足高门槛的单场稳胆（`!group.pick`）：
    - 仅展示一行温和直白的中文说明：**`本日单场稳胆暂空（今日场次盘面分歧较大或未达高胜率门槛，宁缺毋滥；请参考下方组合方案与全五玩法推测）`**。
    - 原首页冗长的「其余 N 场落选原因折叠表与筛选规则说明」移至 `🗄️ 数据与后台`（`scout` 面板顶部折叠区或 `backtest` 说明区），不在首页占屏。
- **（B）三档实战参考组合（`#weekendCombos`）**：
  - 保留 `稳胆 2串1`、`让球博弈 2串1`、`小注高倍 3串1 / 3串4` 三张战术卡片，做彻底视觉减负：
    - 每关仅显示：`场次 · 对阵`、`玩法 · 推荐项 @赔率 (率XX%)`，以及一句简短看点（如核心伤停提示或排名对比，**移除 `有效样本 XXX` 字样**）；点击任一关（`data-focus`）跳转 `🗄️ 数据与后台 -> 单场证据与深度数据`；
    - 底部概率条清晰展示：**`全中概率 XX.X%` vs `未中风险 YY.Y%`** 及 **`含体彩抽水预期回报 ±Z.Z%`**；
    - 第 3 张 3 关卡片保留简洁的 **`3串4` 容错对比框**（`8元4注 · 至少中一注 XX.X% · 全空 YY.Y%` + `模拟 3串4` 按钮 `[data-load-combo][data-cover="1"]`）与一键载入按钮 `[data-load-combo]`。

### 3. 模块二：`💣 二、今日热门避雷`（`#trapBoard`）
- 筛选当前所选 `#day`（当 `#day === ""` 时取全部在售场次）中 `m.trap?.level` 为 `"HIGH"` 或 `"MEDIUM"` 的低赔热门比赛，按 `trap_score` 降序最多展示 **4 张避雷卡**（若当前销售日无触发项，展示一行清爽绿条：`✅ 本销售日暂无触发高危或冷门预警的低赔热门场次`）。
- 每张避雷卡仅用大白话呈现 3 行核心决策信息 + 1 个跳转入口：
  1. **避雷对象**：`[高危避雷]` / `[冷门注意]` 标签（首页不打印 `+25分` 等内部打分） + `${m.match_num} ${m.home_team} vs ${m.away_team}` + `大热方：${m.trap.team} @${m.trap.odds}`；
  2. **踩坑原因（人话版）**：提取 `m.trap.reasons.map(r => r.reason)`（如 *“主力门将缺阵 · 近况或交锋不占优 · 历史同赔实际胜率低于盘口 · 极易一球小胜卡盘”*）；
  3. **💡 替代防冷方向**：基于 `m.analysis.pools.HHAD` 与 `HAD` 自动给出带真实赔率的防冷选项：
     - 若热门为主队（`m.goal_line < 0`）且 `HHAD.D`（让平）模型概率 `>= 24%`：推荐 `防 (${m.goal_line_str})让平 @赔率 或 客受让负 @赔率`；
     - 若热门为客队（`m.goal_line > 0`）且 `HHAD.D`（让平）模型概率 `>= 24%`：推荐 `防 (${m.goal_line_str})让平 @赔率 或 主受让胜 @赔率`；
     - 其余情形：推荐非热门方概率最高的受让选项或平局防冷项 `@赔率`；
  4. 右下角低调按钮 **`后台依据 ↗`**（`data-focus="${m.match_id}"`）。

### 4. 模块三：`🎲 三、今日各场 · 全五玩法推测速览`（`#allPoolsBoard`）
- 按比赛编号/开球时间顺序列出所选 `#day`（`#day === ""` 时为全部在售场次）的所有可用比赛，支持轻量关键词过滤（球队/联赛/编号），让用户**无需点进详情或展开多层抽屉，一眼看全每场比赛 5 大玩法的模型首选推测**：

| 列 / 卡片槽位 | 数据来源（取自既有 `/api/dashboard`） | 首页展示格式要求 |
|---|---|---|
| **1. 场次与对阵** | `match_num`, `league`, `match_time`, `home_team`, `away_team`, `pool_flags.HAD.single`, `fundamentals.injuries` | `周六002 · 英超 20:30`（单关标 `单关`）<br>**`维拉 vs 利兹联`**<br>仅当存在核心主力缺阵（`core.length > 0` 或 `key_gk_out`）时附一行简短标签（如 `客缺4主力` / `🧤一门缺阵`），零首发老伤号绝不展示 |
| **2. 胜平负倾向** | `m.analysis.pools.HAD` 按 `model_prob` 降序首项（未开售则显示 `未开单胜平负`） | 如 **`主胜 @1.95`** `(48%)`；若该首选恰为 `HIGH` 暗雷热门方，追加醒目小标 `⚠️防冷` |
| **3. 让球 / 卡盘推测** | `m.goal_line_str` + `m.analysis.pools.HHAD` 按 `model_prob` 降序首项 + `same_odds_detail.hhad_same_line` | 如 **`(-1)让负 @1.82`** `(51%)`；当 `\|goal_line\| === 1` 且（`HHAD.D` 模型概率 `>= 24.5%` 或五年同线实证让平率 `>= 25.5%`）时，醒目加挂金色徽章 **`⚡防让平(XX%)`** |
| **4. 总进球推测** | `m.analysis.pools.TTG` 按 `model_prob` 降序前 2 项 | 若前两项为相邻球数（如 `2球` 与 `3球`），合并显示 **`2~3球`** `(合XX%)`；否则显示 **`X / Y`** `(合XX%)` |
| **5. 高概率比分** | `m.analysis.pools.CRS` 按 `model_prob` 降序前 2 项（优先具体比分） | 如 **`1:1` `@6.50` / `2:1` `@7.20`** |
| **6. 半全场风向** | `m.analysis.pools.HAFU` 按 `model_prob` 降序前 2 项 | 如 **`平胜` / `胜胜`** |
| **7. 证据入口** | `m.match_id` | **`后台依据 ↗`** 按钮（`data-focus="${m.match_id}"`，点击直达后台对应场次深度报告） |

- **响应式排版硬要求**：
  - 桌面端（`1366×900`）：采用对齐工整的七列网格或清爽数据表，一屏可扫视多场比赛；
  - 手机端（`390×844`）：**自动切换为紧凑双列五玩法卡片布局**（不强迫用户在手机上左右来回拖动超宽表格），且严格保证整页 `document.documentElement.scrollWidth <= 390` 零横向溢出。

---

## 四、`🗄️ 数据与后台`（`#tab-backoffice`）统一收纳中心规范

点击顶栏 **`🗄️ 数据与后台`** 后，进入后台容器 `#tab-backoffice`：
- 顶部显示完整技术同步状态条 `#syncNotice` 与五维全盘概览折叠条 `<details class="all-kpis"><div id="summary"></div></details>`；
- 紧接二级胶囊导航栏 `#backofficeNav`，集中切换 5 个专业子板块（**原有 DOM ID 与交互逻辑 100% 完整保留，不得删减功能**）：
  1. **`🔎 单场证据与深度数据`**（`data-tab="scout"`，默认子板块）：
     - 完整容纳原 `.workspace`（左侧搜索框 `#find` + 独立销售日筛选 `#scoutDay`［默认全部日期，避免跨日点击 `后台依据 ↗` 时找不到比赛］+ 赛程列表 `#fixtures` + `#excluded`；右侧 `#detail` 深度报告：五源概率条、动态权重条、`N_eff` / `Elo`、`lineView` 让平同线模块、五年同赔三层表、官方五维对比表、主力/轮换/已剔除老伤号三层伤停面板、公开证据核验 `#injuries` 与手工证据登记表单 `#evidence`）。
     - 任何位置（首页单场、组合卡、避雷卡、全五玩法表、以及 `🎯 模拟选单` 中的 `[data-info]`「查看证据与分布」按钮）调用 `focusMatch(matchId)` / `showFixture(matchId)` 时，统一执行：切换到 `🗄️ 数据与后台 -> 🔎 单场证据与深度数据`、清空 `#find` 与 `#scoutDay` 过滤以保证目标场次可见、高亮 `.fixture[data-id="${matchId}"][aria-pressed="true"]`、渲染 `#detail` 并平滑滚动到位。
  2. **`📊 五年回测与验证`**（`data-tab="backtest"`）：完整保留 `#futureStats`（首次判断跟踪、五年多源动态权重寻优 `Brier / LogLoss / ECE` 表）、历史赔率回放 `#split / #slot / #group / #pool / #score` 及未来样本留档 `#review / #archive / #tag / #tags`。
  3. **`📒 模拟账本`**（`data-tab="ledger"`）：完整保留 `#btnSettleTickets`、`#ledgerKpis`、`#ledgerChart`、`#ticketsList`（Render 云端只读模式下按既有 `.research-cloud` 规则隐藏或只读）。
  4. **`⚙️ 模型参数`**（`data-tab="settings"`）：完整保留 `#weightControls`、`#cfg_*` 全部滑块与保存/重置按钮（Render 云端只读模式下自动 `disabled`）。
  5. **`🔒 个人实账`**（`data-tab="personal"`，带 `.private` 类）：完整保留 `#balances`、`#entry`、`#addEntry`、`#journal`、CSV 备份导出与 `#restore / #import`（Render 云端只读模式下按 `.research-cloud .private` 严格隐藏）。

---

## 五、自动化测试更新与交付验收门槛（Definition of Done）

Codex 完成前端重构后，必须逐项跑通以下全部验证并在交接账本登记真实输出：

1. **封存集与后端单测 100% 绿灯**：
   - `python -W default -B -m unittest research.test_workbench research.test_relay` → **40 项测试全部 OK，0 警告**；
   - `study-20261225/` 下 19 份封存与黑盒基准文件 SHA-256 零变化。
2. **个人实账隔离浏览器测试适配与通过**：
   - 同步更新 `research/ledger.cjs`：进入页面后先点击 `[data-tab="backoffice"]` 打开后台收纳中心，再点击 `[data-tab="personal"]` 与 `[data-tab="ledger"]` 执行完整 6 笔流水、冲正、CSV 备份恢复与模拟单空库隔离断言；
   - 运行 `python -B -m research.ui_ledger` → 输出 `ledger UI: 6 entries, balance 92.83, reimport +0, simulation empty`。
3. **全量端到端浏览器与零黑话/零溢出验收（`research/browser.cjs`）**：
   - 同步升级 `research/browser.cjs`，新增并跑通以下硬性断言：
     - **顶栏极简断言**：`#mainNav` 可见主导航按钮严格等于 3 个（`plans`、`calculator`、`backoffice`），版本号显示 `v4.1.0`；
     - **首页零黑话断言**：`#tab-plans` 的可见文本 `innerText` 对 `/N_eff|κ=|Elo|Brier|Log Loss|ECE|getMatchCalculatorV1|getFixedBonusV1|首次记录|旧版验证集|动态权重|undefined|NaN/` 正则匹配必须 **0 命中**；
     - **首页三大模块完整性断言**：`#daily` / `#weekendCombos`（含 `3串4` 容错载入）、`#trapBoard`（热门避雷与防冷建议）、`#allPoolsBoard`（全五玩法：胜平负、让球、总进球、比分、半全场）全部正常渲染且无 `undefined / NaN`；
     - **前后台一键联动断言**：在首页点击任一场次的 `后台依据 ↗`（`[data-focus]`），自动激活 `#tab-backoffice` 下的 `scout` 视图，对应 `.fixture[aria-pressed="true"]` 选中且 `#detail` 完整渲染五维基本面、三层主力伤停、五年同赔与动态权重；
     - **双尺寸全视图零溢出断言**：桌面 `1366×900` 与手机 `390×844` 下遍历 `plans`、`calculator` 及 `backoffice` 内全部 5 个子页签（`scout`、`backtest`、`ledger`、`settings`、`personal`），`document.documentElement.scrollWidth <= viewportWidth` 全部成立，控制台与网络 `errors` 为空数组 `[]`，并更新归档截图 `reports/v41-desktop.png`、`reports/v41-mobile.png`、`reports/v41-backoffice.png`。
4. **交接红线（严禁未经审查直接 `git push`）**：
   - 完成本地干净 Git 提交（建议提交信息：`feat(ui): simplify matchday homepage with 5-pool overview & consolidate backoffice hub (v4.1.0)`），更新 `project_state.json` 与 `docs/HANDOFF_LEDGER.md`，保持 `git status` 干净；
   - **严禁直接执行 `git push` 或触发 Render 部署**——交回 Antigravity 完成独立红队审查并报负责人确认后统一上线。
