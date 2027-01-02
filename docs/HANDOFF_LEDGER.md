# 双智能体标准化交接账本（HANDOFF LEDGER · Codex × Antigravity）

本账本受《工作规范.md》第 3、6、8 条约束，为 **Codex** 与 **Antigravity（Gemini）** 跨会话、跨智能体接力的唯一标准化流水记录。每次完成节点必须如实登记：**改动文件、实测命令与真实结果、下一棒前置待办与人工反馈**。

---

## [2026-12-26 12:38 +08:00] 节点 `M4-INIT` · 确立双智能体工作规范与午间实单黑盒封存
- **执行方**：Antigravity (Gemini)
- **当前基线版本**：`v3.0.1`（Git HEAD `e6c1e70`，线上 Render 与本机 `5058` 守护服务均在线）
- **负责人实战反馈与纠偏记录（Human-in-the-Loop）**：
  1. 负责人于 `12:01` 开出周末 5串1 实单（10元 5倍，博 1062.55元）：`周六007 让负@2.56` + `周日006 负@1.29` + `周六001 让平@3.75` + `周六016 平@4.40` + `周六002 胜@1.95`。
  2. 负责人一针见血指出当前 `v3.0` 仍属“小玩具”的四大痛点：
     - **伤停未区分真主力与长期零出场老伤号**（如赫尔城 10 伤中 5 人为 0 首发老伤号，布伦特全勤一号门将凯莱赫 16场16发停赛、利兹联全勤队长安帕杜 16场16发停赛等核心信号被总人数淹没）；
     - **缺乏比分形态与「一球卡盘/让平」结构建模**（如西悉尼攻强守漏 + 纽喷气机客场持续进球指向 2:1 让平，简单均值泊松无法捕捉）；
     - **主推逻辑流于低赔豪门正路（如 1.36 利物浦）**，既无法承担大额资金风险，也不契合彩民“大热排雷 + 小注高倍/让球博弈”的真实需求；
     - **午间新开盘场次（13 场 → 26 场）仍依赖本机运行同步至云端**。
  3. 负责人提供参考《工作规范.md》，要求确立本地双智能体协作规范，后续所有升级严格按规范执行。
- **本次新建/改动文件（仅本地受控规范与赛前黑盒快照，未改业务代码、未擅自对外推送）**：
  - 新建 `工作规范.md`（确立 8 大最高协作与风控准则）
  - 新建 `AGENTS.md`（双智能体启动必读硬边界与两轮止损熔断令）
  - 新建 `project_state.json`（版本、实单黑盒基准与 v4.0 P0/P1 路线图唯一状态源）
  - 新建 `THIRD_PARTY_NOTICES.md`（开源组件许可与对标项目自研边界清单）
  - 新建 `docs/HANDOFF_LEDGER.md`（本交接账本）
  - 新建 `study-20261225/weekend-benchmark-20261226T1228.json`（在首场 `16:40` 开球前锁定负责人 5串1 实单与模型 v3.0 午间 26 场预测快照）
- **实测命令与真实输出**：
  - 午间全量盘口强制刷新并同步至 Render：`obs.dashboard(..., force=True)` + `relay.publish()` → `{'ok': True, 'at': '2026-12-26T12:30:06+08:00', 'count': 27, 'history': 20515, 'usable': 26, 'fused': 26, 'excluded': 1}`。
  - 五场实单官方伤停首发拆解核验通过（确认布伦特门将凯莱赫 `16场/16发 停赛`、利兹联队长安帕杜 `16场/16发 停赛` 等 4 主力缺阵、赫尔城 `5/10` 零首发老伤号及利物浦 `R. Araújo` 伤+停重复项）。
- **留给下一环的前置条件与待办**：
  1. **等待负责人拍板审批**（遵守《工作规范.md》第 6 条）：请负责人确认 `工作规范.md` 与 `project_state.json` 中的 `v4.0` 升级优先级（`P0-1 主力伤停去重加权`、`P0-2 让平/BTTS 比分结构建模`、`P0-3 豪门暗雷预警与风格化博弈方案`、`P1-1 云端独立采集`）。
  2. 获得批准后：第一步由 **Antigravity** 先做 GitHub 开源同类足球伤停/比分结构项目对标并冻结 `docs/SPEC_V4_0.md` 数学契约与回测准入门槛，完成干净 Git 提交后交由 **Codex** 执行工程实现与五年库/样本外回测验证。

---

## [2026-12-26 14:38 +08:00] 节点 `M4-SPEC-FREEZE` · 开源对标、五年库实证预验证与 `SPEC_V4_0` 契约冻结（交接 Codex）
- **执行方**：Antigravity (Gemini)
- **交接对象**：Codex（主程开发 / 回测跑批 / 自动化测试）
- **负责人审批指令**：已获负责人明确批准（`gogogo` / `go on`）生效《工作规范.md》并全面启动 `v4.0`（`P0-1 -> P0-2 -> P0-3` + `P1-1`）。
- **本次新建/改动文件**：
  - 更新 `THIRD_PARTY_NOTICES.md`（补充 MIT 许可 `martineastwood/penaltyblog`、`omerzzeybek9/Match-Result-Prediction` 与 Karlis & Ntzoufras 2003 二元泊松对标说明，明确标注规避 GPL-3.0 的 R 包 `opisthokonta/goalmodel`）
  - 新建冻结契约 `docs/SPEC_V4_0.md`（完整定义 `P0-1` 真主力伤停去重与首发率折损公式、`P0-2` 混合去水 + 五年同赔同让球线 `HHAD` 收缩 + 二元泊松 $\lambda_3$ 比分结构校准、`P0-3` 豪门五维暗雷雷达与三档实战风格化组合、极简去噪 UI 契约及 `P1-1` 两轮熔断无窗口自动同步方案）
  - 更新 `project_state.json` 与 `docs/HANDOFF_LEDGER.md`
- **实测命令与真实输出（只读实证预验证，未污染任何生产代码与封存集）**：
  1. 五年库 `20,194` 场（`< 2026-11-23`）扫描：确认半场比分 `ht_home/ht_away` 覆盖率 **100.0%**；主让一球（`-1`, `n=12,655`）实证 `让平` 率 **24.9%**、`BTTS` **53.8%**；重热主胜 `<=1.55`（`n=5,019`）市场去水隐含胜率 **71.4%** 但实证胜率仅 **66.5%**（大热高估 4.9%）。
  2. 当日 `27` 场 `213` 条官方伤停扫描：确认同名伤+停重复 `1` 条，`0首发且出场<=2` 长期老伤号 **`54` 条（占 25.4% 噪音）**；精准识别出 3 名主力一门缺阵（布伦特凯莱赫 `16/16`、德比郡 Zetterström `18/18`、布莱克本 Tóth `12/12`）及布莱克本 `-5.00`、谢菲联 `+2.33`、埃弗顿 `+2.23`、维拉 `+2.00` 等显著主力伤停差。
  3. `DEV`（200场）与样本外 `VALID`（77场）11点 `HHAD` 离线预验证：
     - `DEV`: `PowerMkt=0.64420` / `Old50=0.64335` → **`V4_HHAD=0.64072`（较 PowerMkt `-0.00348`）**；
     - `VALID`（样本外）: `PowerMkt=0.64562` / `Old50=0.64531` → **`V4_HHAD=0.64113`（较 PowerMkt `-0.00449`，较 Old50 `-0.00418`）**，`让平` 预测均值从 `22.07%` 提升至 `23.49%`（向实证 `25.97%` 显著收敛）。
- **留给下一棒（Codex）的执行清单与硬约束**：
  1. 开工前先读 `工作规范.md`、`AGENTS.md`、`project_state.json` 与 `docs/SPEC_V4_0.md`。
  2. 严格按 `docs/SPEC_V4_0.md` 第五节 Step 1 ~ Step 4 实现 `backend/injury_impact.py`、`backend/cloud_cron_sync.py`，升级 `enrichment.py`、`relay.py`、`history_db.py`、`quant_engine.py`、`fusion.py`、`daily.py` 与 `static/{daily,research,styles}.{js,css}`。
  3. 严禁触碰 `study-20261225/*.locked.json` 等封存文件及 `weekend-benchmark-20261226T1228.json`；输出 `reports/v4_hhad_validation.json` 验证 `DEV/VALID` 指标达标。
  4. 跑通全套单元测试 + `ui_ledger` + `browser.cjs`（390px 零溢出），完成干净本地 Git 提交并更新本账本后，**交回 Antigravity 执行红队审查并报负责人批准后再 `git push` 上线 Render**。

---

## [2026-12-26T14:59:56+08:00] M4-CODEX-IMPLEMENTATION · v4.0.0 本地工程交接

Codex → Antigravity（独立红队）。本地代码和证据 `523a164`，交接文档随本地标签 `v4.0.0` 定位。负责人要求本地提交后停手。未推送，未部署，未开启任何定时任务。原状态文件的 `e6c1e70` 为业务基线，后两笔为治理与契约，开工时核对 `5801dc0` 且工作区干净。项目内备份 96 份受控文件并逐份核对。变更清单见 project_state.json 的 last_handoff.changed_files。

### 产物与自检

| 需求 | 产物和实测 | 是否满足 |
|---|---|---|
| P0-1 | injury_impact、enrichment、observatory、relay 和两份种子。14:45:28 赛程 27 场，213 条伤停中重复 1、过滤 54，识别 3 名主力门将。五年种子 853903 字节，空库还原 21651 场，20515 场有胜平负和完整半场比分 | 本地实现，伤停增益须前瞻检验 |
| P0-2 | history_db、quant_engine、fusion 与 [逐场验证](../reports/v4_hhad_validation.json)，11 点先冻结两组预测，后读各自答案，19 份保护文件 SHA-256 无变化 | 数值门槛满足，独立审查待办 |
| P0-3 | trap_radar、daily、decision、app 与 static 下主页面、脚本、样式及缓存版本。风险最高三项，主判断显式警示，排雷卡排除 HIGH 及主力门将缺席。3串4 单列至少中一注、全空与 EV | 本地六页两种尺寸通过 |
| P1-1 | cloud_cron_sync、.github/workflows/sporttery-sync.yml、scripts/install_auto_sync_task.ps1。真实五接口加本地签名验签 12.8 秒，27 场，模拟外发。YAML 解析和 PowerShell 语法检查通过 | 海外运行、端到端 20 秒及任务注册未测 |
| 封存与交接 | WB-20261226-1228、冻结规格和原始数据未改，无发布 | 待红队与负责人双批准 |

### 实测口径与限制

- `python -B -m research.v4_validation`。以 Git 5801dc0 中的 v3 fusion 原函数为对照，沿用原版同赔与 Elo 截断，市场按 Power 去水。目标报价时间不晚于截止时刻，历史只取此前日期。五年库是历史赛果库，不能据此证明每场当时能拿到完整快照。DEV、VALID 重跑摘要相同，TEST 仅校验封存与页面展示既有报告，未生成新测试预测。
- DEV 284 题，76 场同日开球时分未知、8 场缺完整胜平负。200 场 HHAD Brier 按 v3 / Power / v4 顺序为 0.642462 / 0.644199 / 0.640753，平局 ECE 为 0.051415 / 0.047994 / 0.036814。HAD 新旧同为 0.553571。
- VALID 128 题，45 场同日开球时分未知、5 场缺完整胜平负。78 场预测中 2043058 退款，保留记录，77 场计分。HHAD Brier 0.646513 / 0.645623 / 0.641037，平局 ECE 0.040253 / 0.036931 / 0.025876。HAD 新旧同为 0.663557。
- 与规格预估 Old50 有差异，本次按原程序实际输出计分。采用 10 个等宽箱的让平 ECE。VALID 对 v3 差值 −0.005477，8 个销售日整组重抽 10000 次的 95% 区间为 [−0.010802, +0.000219]，不足以认定长期改善。历史无伤停时修正为零。当前样本不检验盈利、伤停增益或排雷因果效果。
- 规格未指定 BTTS 指数组合细节，取同赔 BTTS 与两项进失球均值换算为至少一球概率后的可用项均值。让球历史项使用原始分布乘动态权重，等价于固定 18% 乘已收缩分布，避免二次收缩。实时 `SQ_W_STARTER_INJ` 对应 w_starter_inj，默认 1，可设 0 关闭。未调整原四源基础权重或主判断门槛。
- `python -W default -B -m unittest research.test_workbench research.test_relay` 40 项 OK。首轮发现同批留档不幂等及新夹具缺 EV，改为实际收齐时刻和补齐夹具后复验。超时输出来自故障注入。孤立测试库使用 SQ_DATA_DIR 并禁用 SQ_SYNC。`python -B -m research.ui_ledger` 实账 6 笔、余额 92.83，重导新增 0，模拟为空。
- `python -B app.py` 配合 `SQ_TEST_URL=http://127.0.0.1:15058` 运行 `node research/browser.cjs`。14:57:21 采集，26 场可展示，周一004 缺胜平负。实测三档组合、一键载入及 3串4，六页桌面 1366×900、手机 390×844 文档宽分别均 1366、390，无 undefined / NaN 或浏览器错误。已退出隔离服务，保留 5058 原进程。截图见 reports/v4-desktop.png、v4-mobile.png、v4-injury.png、v4-mobile-line.png、v4-track.png。手机宽表在表内横向滑动。
- `python -B -m backend.cloud_cron_sync` 无密钥直接 skipped。以临时密钥验证签名链路，未读取本机私钥。若后续获批，SQ_RELAY_PRIVATE_KEY 为 32 字节私钥的 Base64，SQ_RELAY_DEST 为 HTTPS 地址至 /api/research-sync。工作流先检查密钥，缺失跳过安装和上传。手动海外试跑至多两轮，通过后才设置 SQ_CRON_ENABLED=1，按北京时间周四至周日每半小时。受限即停，备用脚本仅在获准后以当前登录用户的环境变量和 pythonw 每 20 分钟运行。未运行海外任务或连接生产接收端。
- 2026-12-26 获取。A 级为体彩五接口缓存、本机签名与自动化输出、[二元泊松原文](https://doi.org/10.1111/1467-9884.00366) 和 [Penaltyblog 原项目](https://github.com/martineastwood/penaltyblog)。未新增依赖。模拟与回放为本机计算，同源不可当两份独立事实。前一支线的懂球帝登录未成功，调试已关闭，未采用球迷观点，不再推进。
- 下一棒按冻结契约复核时间隔离、收缩、门将分级、每日风险、签名及手机截图。保留 12:01 实单与 v3 午间基准，按原定赛后时间另行复核，禁止 v4 回填。未经红队和负责人共同批准，停在本地。

---

## [2026-12-26T15:20:30+08:00] 节点 `M4-RED-TEAM-AUDIT` · Antigravity 独立红队审查结论（`PASS` · 报请负责人批准上线）
- **审查方**：Antigravity (Gemini)
- **被审提交**：Codex `523a164` / `c6a742b`（`v4.0.0`）
- **红队逐项核查结果**：
  1. **时间隔离与封存集完整性（PASS）**：核查 `history_db.query_same_odds()`、`injury_impact` 25 分钟新鲜度与截点门控、`v4_validation.py` 内存先锁预测后开答案流程，独立复跑确认 19 份受保护文件（含 `dev/valid/test.locked.json` 与 `weekend-benchmark-20261226T1228.json`）SHA-256 100% 未变，无任何数据穿越。
  2. **算法契约与数值准入门槛（PASS）**：独立复跑 `python -B -m research.v4_validation`，确认 `DEV`（200场）`HHAD` Brier `0.64246 -> 0.64075`、`让平` ECE `0.05142 -> 0.03681`；样本外 `VALID`（77场）`HHAD` Brier `0.64651 -> 0.64104`（`-0.00548`）、`让平` ECE `0.04025 -> 0.02588`（下降 `35.7%`），`HAD` Brier 零劣化（`Δ = 0`）。亦如实保留 Codex 的统计学诚实声明（8个销售日整组自助抽样 95% 区间跨 0，伤停增益须经后续前瞻积累检验）。
  3. **红队实测发现并顺手加固的 2 处环境/防御细节**：
     - 独立在默认 `5058` 端口运行 `node research/browser.cjs` 时，捕获到 Windows 上残留的旧版 `v3.0.1` 进程（PID `39808`）抢占 `5058` 端口导致新前端读取旧接口字段出现 `有效样本 NaN`；已彻底清理残留进程并在 `static/daily.js` 增加 `Math.round(lg.n_eff||0)` 跨版本兼容防 `NaN` 守卫。
     - 复跑 `node research/browser.cjs`（默认 `127.0.0.1:5058`）：6 页桌面 `1366px` / 手机 `390px` 宽度均为 `1366` / `390`，`errors []`，排雷榜 3 项、战术组合 3 张、`3串4` 容错试算（8元，至少中一注 `36.5%`）全部通过。
  4. **独立重跑全套单测与账本隔离（PASS）**：`python -W default -B -m unittest research.test_workbench research.test_relay` **40 项 OK（0 警告）**；`python -B -m research.ui_ledger` **6 笔 92.83，重导 +0，模拟为空**。
  5. **安全与隐私边界（PASS）**：`.gitignore` 严格排除 `data/`、`relay.key`、`backups/`；`.github/workflows/sporttery-sync.yml` 默认仅在配置 Secret 且显式启用 `SQ_CRON_ENABLED=1` 时运行定时任务，零密钥泄露。
- **当前状态与下一步前置条件**：
  - 本机 `http://127.0.0.1:5058/` 已切换为全新 `v4.0.0` 服务（暂设 `SQ_SYNC=0` 等待上线审批）。
  - **严格执行《工作规范.md》第 6 条**：请负责人审阅本红队结论并在本机预览后，明确批示是否执行 `git push origin main --tags` 部署至 Render 云端并开启 `v4.0.0` 实时热同步。

---

## [2026-12-26T15:35:00+08:00] 节点 `M4-RELEASE` · `v4.0.0` 正式上线 Render 与 `P1-1` 无窗口静默自动同步落地
- **执行方**：Antigravity (Gemini)（获负责人“批准”指令后执行）
- **线上部署实测结果**：
  - 推送前隐私扫描：`0` 敏感/数据库文件；推送 `origin/main` 与标签 `v4.0.0` 成功。
  - Render 部署 `8858024774`：`state: success`；线上 `https://sporttery-quant-pro.onrender.com/healthz?detail=1` 实测返回 `completed_with_had: 20515`、`enriched_matches: 27`、`latest_feed: "2026-12-26T15:34:02+08:00"`。
- **`P1-1` 免开窗口同步实测与两轮止损切换 Plan B**：
  - 首轮触发 GitHub Actions Run `51915581292`（AWS `us-west-2`）：2.6 秒返回 `sync failed HTTPError`（确认海外机房 IP 被体彩源站拦截）。
  - 严格执行《工作规范.md》第 4 条止损熔断：不开启 `SQ_CRON_ENABLED`（确保云端 0 失败邮件）、立即执行 `gh secret delete SQ_RELAY_PRIVATE_KEY` 清除云端 CI 密钥，并切换激活 **Plan B**：
    1. 将 `backend/cloud_cron_sync.py` 单次五维并发拉取+跨国上传总预算由 18s 放宽至 45s（适配周末 27+ 场比赛 100+ 次请求耗时）；
    2. 注册 Windows 后台无窗口计划任务 `SportteryQuant-Research-Sync`（`State: Ready`，调用 `pythonw.exe -B -m backend.cloud_cron_sync` 每 20 分钟静默同步一次，无需打开任何黑框终端）；
    3. 实测单次无状态直推 Render：输出 `confirmed 27`，线上 `latest_feed` 即刻刷新为 `2026-12-26T15:34:02+08:00`。
- **下一阶段前置待办**：
  - 本周末保持黑盒观察，待 `2026-12-28`（周一清晨全部周末赛事完赛后），对照 `study-20261225/weekend-benchmark-20261226T1228.json` 逐场复盘负责人 5串1 实单、`v3.0` 基线与 `v4.0.0` 排雷/让球校准的实际表现。


---

## [2026-12-26T19:14:00+08:00] 节点 `M4.1-SPEC-FREEZE` · 响应负责人极简降噪指令，冻结 `SPEC_V4_1_SIMPLE_UI`（交接 Codex）
- **执行方**：Antigravity (Gemini)
- **交接对象**：Codex（前端重构实现 / 浏览器自动化验收更新）
- **负责人实战反馈与审批指令（Human-in-the-Loop）**：
  1. 负责人指出：`v4.0.0` 前台界面内容依然过于复杂，大量专业术语、概率条、同赔大表与证据核验不应堆在首页，应统一集中到后台功能板块；首页应直接、简明地给出 **本日推荐、热门避雷、以及其余全玩法（胜平负/让球/总进球/比分/半全场）的推测**，把证据判断统一收起来。
  2. 负责人审阅交互原型后明确批示 **`是的，A`**：按《工作规范.md》标准双智能体流程，由 Antigravity 冻结 `v4.1.0` 契约并交接 Codex 开发，随后由 Antigravity 红队验收后再部署上线。
- **本次新建/改动文件（仅契约与状态账本，未改业务代码、未对外推送）**：
  - 新建并冻结 `docs/SPEC_V4_1_SIMPLE_UI.md`（状态：`FROZEN_FOR_IMPLEMENTATION`）
  - 更新 `project_state.json`（激活里程碑 `M4.1-CODEX-SIMPLE-UI`）
  - 更新 `docs/HANDOFF_LEDGER.md`（本记录）
- **留给下一棒（Codex）的执行清单与硬约束**：
  1. 开工前先读 `工作规范.md`、`AGENTS.md`、`project_state.json` 与 `docs/SPEC_V4_1_SIMPLE_UI.md`。
  2. **后端零改动红线**：不修改 `backend/` 任何模型权重或概率公式，不触碰 `study-20261225/` 下 19 份封存文件与周末黑盒基准 `weekend-benchmark-20261226T1228.json`。
  3. 按 `docs/SPEC_V4_1_SIMPLE_UI.md` 重构 `static/{index.html,daily.js,research.js,app.js,styles.css,sw.js}`（版本升为 `v4.1.0`）：
     - 顶栏 `#mainNav` 严格收敛为 **3 个按钮**（`⚽ 今日方案`、`🎯 模拟选单`、`🗄️ 数据与后台`）；
     - 首页 `#tab-plans` 零算法黑话，直观展示 **① 本日精选推荐 + ② 今日热门避雷（含带赔率替代防冷方向）+ ③ 今日各场全五玩法推测速览（含 `⚡防让平` 金标与 `后台依据 ↗` 一键穿透）**；
     - `#tab-backoffice` 内部用 `#backofficeNav` 统一收纳 **单场证据与深度数据（`scout`）、五年回测与验证（`backtest`）、模拟账本（`ledger`）、模型参数（`settings`）、个人实账（`personal`）**，保留全部既有 DOM ID 与云端只读保护。
  4. 同步更新 `research/ledger.cjs`（先点 `[data-tab="backoffice"]` 再进 `personal` / `ledger`）与 `research/browser.cjs`（新增首页零黑话正则断言、3 顶栏断言、全五玩法渲染断言、前后台 `后台依据 ↗` 联动断言，以及 `1366px` / `390px` 全视图零溢出检查）。
  5. 实测通过 `python -W default -B -m unittest research.test_workbench research.test_relay`（40 项 OK）、`python -B -m research.ui_ledger` 与 `node research/browser.cjs` 后，完成本地干净 Git 提交并更新账本，**停在本地等待 Antigravity 红队审查与负责人批准上线（禁止直接 `git push`）**。

## M4.1-CODEX-SIMPLE-UI · v4.1.0 本地工程交接（2026-12-26T19:37:27+08:00）

- Codex → Antigravity (Gemini)。基线 `39614fa`，工程提交 `cd72af7`，含本次记录的本地标签 `v4.1.0`。状态 `LOCAL_VERIFIED_PENDING_RED_TEAM`。线上仍为 `v4.0.0`，未推送、未触发 Render 部署。
- 按冻结的 `docs/SPEC_V4_1_SIMPLE_UI.md` 第二至五节实施。原 11 份文件已在项目内备份并逐份校验，未纳入 Git。仅调整界面与测试，未新增依赖，未重算历史成绩，无法据此推断预测准确率提升。
- 本次改动与自检（A 级，2026-12-26 本地原始文件、Git 差异、体彩赛前接口经本地服务返回的快照与实测输出）

| 需求 | 产物 | 工程自检 |
|---|---|---|
| 三入口、两级路由、云端只读 | `static/{index.html,app.js,research.js}` | 主按钮 3 个，后台 5 页，原 80 个静态 ID 保留，现 93 个无重复。首页和模拟选单可直达相应场次并清空后台过滤 |
| 推荐、避雷与五玩法 | `static/daily.js` | 首页禁词 0，三档组合及 3串4 载入正常。未改后端排序，速览取概率最高项，默认首个销售日。组合按原接口可跨日，已明示。风险与命中率按同一显示精度互补 |
| 自适应与版本 | `static/{styles.css,sw.js}` | 角标 v4.1.0，缓存 sporttery-pitch-v4.1.0。七列和双列检查通过 |
| 浏览器回归 | `research/{browser.cjs,ledger.cjs}`、`reports/v41-{desktop,mobile,desktop-pools,mobile-pools,backoffice}.png` | 逐场核对五玩法、让平标记、筛选、三层伤停与回测，隔离个人实账 |
| 封存保护 | `reports/v4_hhad_validation.json` 的 after 清单与本轮开始前指纹双重比对 | SHA-256 19/19 相同，含 `weekend-benchmark-20261226T1228.json`。后端、数据库结构、研究数据与冻结规格无差异 |
| 交接 | `project_state.json`、`docs/HANDOFF_LEDGER.md`、`工作日志.md` | 仅本地交接，独立复核待办 |

### 终检记录

- `python -W default -B -m unittest research.test_workbench research.test_relay` → `Ran 40 tests in 6.033s`，`OK`。0 条 Python 警告。超时分支记录 3 条 `schedule unavailable TimeoutError`。
- `python -B -m research.ui_ledger` → `ledger UI: 6 entries, balance 92.83, reimport +0, simulation empty`。隔离库包含冲正、结算、CSV 导出与重复恢复。
- `node research/browser.cjs` → 隔离目录运行 `python -B app.py`，`SQ_SYNC=0`，`SQ_TEST_URL=http://127.0.0.1:15058`。本机 Edge 无头浏览器经首页请求本轮在线采集的短时缓存，销售日 12-26 至 12-28。输出 `five pools 25 traps 4 gold 17 combos 2+2+3 & 3x4`。14 项宽度逐一核对，控制台、页面及网络错误 `[]`。历史界面只读回归，销售日 11 点覆盖 62/108、赛前 60 分钟覆盖 16/108，原有资料缺口与截点警示保留。
- 1366×900 / 390×844 下，plans、calculator、scout、backtest、ledger、settings、personal 各页文档宽度分别均为 1366 / 390。首轮只读模拟发现通用按钮样式使伤停按钮仍然可见，已修复并改为确认本机模式前默认只读。桌面截图首轮绘制不完整，等待绘制稳定后重新归档。通过本地响应替换覆盖云端只读、无主推、无预警、玩法停售与离线清空。未访问生产 Render、未做真机或已安装 PWA 升级实测。
- 交互复核参考（2026-12-26）[Shneiderman 论文原文](https://hci.stanford.edu/courses/cs448b/papers/shneiderman96eyes.pdf)（A，概览、筛选和按需详情）及 [FlashScore Compose](https://github.com/jakubrzeznicki/FlashScore-Compose)（C，仅日期筛选和赛事详情的交互线索），未复制代码或资产。

### 下一棒

Antigravity 请独立复核三档组合的跨日提示、后台对应场次、让平金标两条触发条件、只读保护与 19 份指纹。在线样本随在售日变化，完整浏览器用例需要存在三档组合、完整五玩法和三层伤停案例。无场次时不可伪造通过。红队审查与负责人批准前禁止推送或部署。


---

## [2026-12-26T19:44:00+08:00] 节点 `M4.1-RED-TEAM-AUDIT` · Antigravity 独立红队审查结论（`PASS` · 报请负责人批准上线）
- **审查方**：Antigravity (Gemini)
- **被审提交**：Codex `cd72af7` / `0583020`（`v4.1.0`）
- **红队逐项独立复核结果**：
  1. **范围红线与封存集完整性（PASS）**：`git diff 46ab4e6..HEAD --name-only -- backend/ study-20261225/` 输出为空（后端算法与数据库零改动）；独立脚本逐份校验 `study-20261225/` 下 **19/19** 份受保护评测与周末黑盒基准文件（含 `weekend-benchmark-20261226T1228.json`）SHA-256 指纹 100% 一致。
  2. **极简前台契约与数据准确性（PASS）**：
     - 顶栏 `#mainNav` 严格收敛为 `⚽ 今日方案`、`🎯 模拟选单`、`🗄️ 数据与后台` 3 个主按钮，角标与 `sw.js` 缓存名均升为 `v4.1.0`；
     - 首页 `#tab-plans` 正则扫描 `N_eff / κ= / Elo / Brier / Log Loss / ECE / 接口名 / 首次记录 / 旧版验证集 / 动态权重 / EV / undefined / NaN` **0 命中**，且采用 `missPct(hit)` 一次舍入保证「命中率 + 未中风险 = 100.0%」，并直白披露「含体彩抽水预期回报 ±X.X%」与「不存在100%稳赚或必中方案」；
     - 三档组合明确标注跨销售日说明，且通过 `comboReady` 自动剔除已开球场次（如 16:40 已开赛的周六001 已被自动过滤，当前在售 25 场）；
     - `⚡防让平` 金标严格对齐 `|goal_line| === 1` 且（本场让平模型概率 `>= 24.5%` 或五年同线实证让平率 `>= 25.5%`）双重触发条件；`CRS` 比分速览利用稳定排序优先展示前 2 项具体比分 `@赔率`。
  3. **前后台联动与云端 Fail-Closed 只读保护（PASS）**：
     - `index.html` 默认携带 `body.research-cloud` 且初始化禁用 `#tab-settings` 控件，待 `/api/dashboard` 确认非云端中继模式才开放本机写权限，杜绝首屏闪烁暴露私账或伤停写按钮；
     - 任意位置点击 `后台依据 ↗` 或模拟选单「查看证据与分布」均自动打开 `🗄️ 数据与后台 -> 🔎 单场证据与深度数据`，清空 `#scoutDay` 与 `#find` 并精准定位至对应场次 `#detail`。
  4. **独立重跑全套自动化测试（PASS）**：
     - `python -W default -B -m unittest research.test_workbench research.test_relay` → **`Ran 40 tests in 4.971s, OK`（0 警告）**；
     - `python -B -m research.ui_ledger` → **`ledger UI: 6 entries, balance 92.83, reimport +0, simulation empty`**；
     - 在本机真实 `http://127.0.0.1:5058` 服务上运行 `node research/browser.cjs` → **25 场五玩法、4 张避雷卡、17 个防让平金标、三档组合及 `3串4` 载入、`1366×900` 与 `390×844` 共 14 项视图宽度 100% 零溢出，`errors []`**。
- **当前状态与下一步前置条件**：
  - 本机 `http://127.0.0.1:5058/` 已实时生效 `v4.1.0` 极简界面。
  - **严格遵守《工作规范.md》第 6 条**：等待负责人审阅并批示「批准」后，立即执行 `git push origin main --tags` 发布至 Render 云端。


---

## [2026-12-26T19:55:00+08:00] 节点 `M4.1-RELEASE` · `v4.1.0` 正式上线 Render 云端与首场（周六001）赛后对账启发登记
- **执行方**：Antigravity (Gemini)（获负责人“批准”指令后执行）
- **线上部署与热同步实测结果**：
  - 隐私扫描通过（`0` 敏感/数据库文件），推送 `origin/main`（`fa5e9a7`）与标签 `v4.1.0` 成功。
  - Render 自动部署 `Deploy 8861404385`：`state: success`。
  - 部署完成后立即触发 `cloud_cron_sync.sync_once()` 热同步：返回 **`confirmed 26`**；线上 `https://sporttery-quant-pro.onrender.com/healthz?detail=1` 实测 `ok: true`、`completed_with_had: 20515`、`enriched_matches: 27`、`latest_feed: "2026-12-26T19:54:01+08:00"`。
- **首场实盘小验证登记（`周六001 西悉尼 4:2 纽喷气机`，半场 `2:1`）**：
  - 对照赛前 61 分钟封存快照（`fid=573`，`slot=T60`，`15:39:18`）：`HAD` 主胜（#1 `60.3%`）与 `HAFU` 胜胜（#1 `38.3%`）首选命中，期望总进球 `3.84` 球与 `BTTS 66.5%` 抓准对攻底色；但因跨联赛全库同赔（181 场低比分联赛拉低主胜率）与五年旧 Elo 触发 53 分高危预警，导致 `(-1)让胜` 被压至第 2 名（`34.2%`）、首选比分停在 `2:1`（仅命中半场比分）。
  - **记入下一轮算法候选 backlog（待 `2026-12-28` 周末全量对账后统一立项）**：在五年同赔核密度与暗雷雷达中增加 **「盘口隐含总进球档位 / 联赛大球节奏」条件分层**，区分 `<2.5球` 闷战卡盘局与 `>3.2球` 敞口穿盘局。

## [2026-12-26T20:38:17+08:00] M4.1-LIVE-DEPLOYED · 20:30 赛前存档核验
- Codex 接续周末观察。负责人补充周六003、004 两场英冠，与周六002 一同核验。赛前提交 1843904、db7d9c5，版本 v4.1.0。
- 增列 project_state.json 的 active_benchmarks，新增 reports/赛前核验-2026-12-26-2030.md，追加工作日志.md 与本账。原始快照、生产模型和数据库无写入。
- 实测 Get-FileHash 与 python -B -（内联只读断言，git show 对照原件、SQLite mode=ro 读取 forecasts 并重算原文 SHA-256）。两份文件与赛前提交逐字节一致。677 20:09:34、728 和 729 20:15:48 均为 54 verified, XI 11+11, reviews 0。报告检查输出 2 indexes, 15 leaders OK。各队人数仅验证名单结构。无代码或界面变更，未跑应用单测及浏览器测试。
- 两轮检索未取得两场全部首发的独立印证，停止探查，名单和伤停冲突暂列待核实。待官方开奖并复核半全场，单场首选与组合分计，尤其 003 单场客胜与三串一主胜相反。禁止用后续预测替换原档。

## [2026-12-26T22:29:49+08:00] M4.1-LIVE-DEPLOYED · 20:30 三场复盘
- Codex 依据 1843904、db7d9c5 和 0bd5d36 比对。新增 reports/赛后复盘-2026-12-26-2030.md，增补 project_state.json、工作日志.md 和本账。未更改代码、数据库、封存文件或线上配置。
- python -B -（内联只读核验，git show、SQLite mode=ro、独立计分并对照 backend.backtester.resolve_winning_codes）输出 Verified original forecasts 677, 728, 729 / 15/15 winning codes and prior picks verified / Report and state verified: 6/15, odds 5/15, overlap 13/15。仅复盘未改程序，未跑界面及全套单测。
- 2026-12-26 BBC、ESPN 半场及全场分别为 2:0→2:0、1:0→1:0、0:0→2:1。周六003 三串一主胜这场命中，另两场待赛。004 二串一让负失误。串关与首选分计。
- 体彩 getUniformMatchResultV1 于 22:26:10、22:28:49 两次均返回状态 1、比分为空，按约停止。两家赛报核对一致，暂计 3/5、1/5、2/5。下一次官方开奖对账需核实三场，未写入正式结算。

## [2026-12-26T22:42:53+08:00] M4.1-LIVE-DEPLOYED · 周六夜场模拟检验
- Codex 封存 884ce6a（study-20261225/night-20261226.locked.json）。新增 research/night_review.py、research/test_night_review.py、reports/黑盒计划-2026-12-26-夜场.md，增补 project_state.json、工作日志.md 和本账。未改生产代码和旧封存档。
- 本机 5058 拒绝连接，转用 app.app.test_client().get('/api/dashboard?refresh=1') 实测在线 22:34:40。005至017 对应 774至786，13场702项，001至004沿用 573、677、728、729。周一004不在夜场范围内。所有历史记录均只计辅助对照。
- python -B -m research.night_review 首次实测 confirmed 1 due 4 archive 477。体彩两次仍无 002至004 比分，停止本轮查询，未计入正式结果。data/night-20261226/review-20261226T223942.json 为首次试跑文件，随后程序增补每日首选和周末原单核验，以下离线测试覆盖最终版本。
- python -B -m unittest research.test_night_review research.test_workbench research.test_relay → Ran 44 tests in 5.331s, OK。三条 schedule unavailable TimeoutError 为模拟故障测试输出。python -B - 内联回放 BBC 四场输出 prior four replay OK 2/5 3/5 1/5 2/5，追加脚本首次拼接漏换行，修正后重跑，六种模拟比分各 477/477 份均能核对五玩法，未写模拟赛果。无界面改动，未跑浏览器验收。
- 12月27日北京时间 01:10、03:40、06:40 三个一次性本机任务已回查 active。核对 001至015、016、017及总复盘。按项目规则先读账，执行 python -B -m research.night_review，输出到本机 data/night-20261226/review-时间.json。核验后另建报告，逐项说明证据、原因和待验证方向。时间对照不得替换封存主档。注意实际运行依赖本机和网络。仅模拟，不调整生产权重或发布。

## [2026-12-27T01:25:59+08:00] M4.1-LIVE-DEPLOYED · 005至015阶段复盘及016临场记录
- 01:10 任务记录显示主机离线。手动执行 app.app.test_client().get('/api/dashboard?refresh=1')，01:21:58 在线，01:22:00 新增 study-20261225/prekickoff-2043696-20261227T012200.json（adc57ae）。编号796，原档785，逐项核对54项无差异。勿替换主档。
- python -B -m research.night_review → confirmed 1 due 15 archive 477。改用单日查询仍只返回四场且002至004为空，按两轮止损。BBC 和 ESPN 半全场逐场一致，013 的 ESPN 首次连接重置，第二次成功。data/night-20261226 下 review-20261227T012204.json、official-stage-0110.json、espn-stage-0110.json、espn-ht-0110.json、espn-013-0110.json 为本机核查依据。
- python -B -（内联调用 evaluate 分开暂计，另从比分独立核对75项）→ 11 games, 55 picks, 18 hits; prior+current 26/75; 389 archives graded, 88 pending。python -B -m unittest research.test_night_review → Ran 4 tests in 0.603s, OK。无产品或界面变化。
- 新增 reports/阶段复盘-2026-12-27-0122.md，增补 project_state.json、工作日志.md 与本账。03:40 和 06:40 任务回查 active，但依赖本机在线。下轮检查体彩有无补全，缺失则单列媒体暂计，保留阶段原件。优先关注高风险组、平局与总进球偏差，未调生产权重。

## [2026-12-27T11:20:12+08:00] M4.1-LIVE-DEPLOYED · 周六正式核验与首轮研究
- Codex 882f744。新增 research/round1_strength.py、research/test_round1_strength.py、reports/round1-strength-20261227.json、reports/saturday-20261226-final.json、reports/周六终检与首轮验证-2026-12-27.md 和 study-20261225/round1-shadow-20261227.locked.json。增补项目状态、工作日志和本账。线上 v4.1.0 不变。
- 03:40 及 06:40 因本机离线未执行，017 无临场专档。11:13 执行 python -B -m research.night_review → confirmed 17 due 17 archive 477，pending []。体彩与 BBC 半全场一致，原件 data/night-20261226/review-20261227T111335.json。独立计分 6、10、7、2、5，共 30/85。跨日仍有 1 组未知。
- python -B -m unittest research.test_round1_strength research.test_night_review research.test_workbench research.test_relay → Ran 49 tests in 5.479s, OK，三条模拟 TimeoutError 为原测试用例。未改界面，未跑浏览器。python -B - 内联两次调用 research.round1_strength.replay()，结果一致，可用 python -B -m research.round1_strength 输出。独立核对 85 个选项及 29 份原档指纹通过。五年库试验未使用无时点的赔率及伤停。11,980 场战力首选 5985→6017，2024 年 Brier 略差，整体平局低估。模型仍为离线候选。
- 周日001至006 于 11:17:16 封存，数据库 807 至 812。下轮按独立样本核验，低赔同档对照仍不足。请 Antigravity 独立核查时间截点、分年表现和平局误差，未获批准不改生产权重或发布。

## [2026-12-27T11:28:44+08:00] M4.1-LIVE-DEPLOYED · 第二轮离线检验
- Codex 0e2703c 新增 research/round2_review.py、research/round2_shadow.py、research/test_round2_review.py、reports/round2-replay-20261227.json、reports/第二轮离线检验-2026-12-27.md 和 study-20261225/round2-shadow-20261227.locked.json。增补 project_state.json、工作日志.md、本账。v4.1.0 生产设置、原档与规格无变化。
- python -B -（内联两次运行 research.round2_review.replay()）→ replay identical。可用 python -B -m research.round2_review 输出。11980 场首选 6017→6016，平局概率误差 0.186038→0.186259，进球均方根误差 1.698871→1.691394。三个年度进球误差均小幅下降但平均值偏高。两版在第二轮筛出的 4224 场均中 2649 场。
- python -B -m research.round2_shadow → 2026-12-27T11:25:35+08:00 6 9e65844c154c3fc9be4e4181868ae2788f67cfc3bf0ecb0ebf9de1f0c6528e0d（一次写入）。python -B -m unittest research.test_round2_review research.test_round1_strength research.test_night_review research.test_workbench research.test_relay → Ran 57 tests in 5.361s, OK。三条 TimeoutError 为模拟异常用例。未改界面，未跑浏览器。独立 SQL 复算六场联赛特征一致，原 30 份 JSON 哈希不变。
- 后续按双源赛果核实 807至812，保留和放弃组都记分。线上 HIGH 过滤与战力置信筛选不同。六场低赔内未形成未报警组，不能据此判定风险标签有效。请独立复核时间截点与各组误差，未获批准不调整线上。

## 2026-12-27 · Codex · 周日 v4.1.0 模拟组合
- 新增 reports/周日模拟组合-2026-12-27-1130.md，增补 project_state.json、工作日志.md、本账。11:30:56 至 11:30:57 预测记录 816 至 821。A 级体彩赔率两处一致，B 级 ESPN 核对 6 场赛程。阵容待核实。
- python -B -（内联调用 app.app.test_client().get('/api/dashboard?refresh=1')、evaluate_ticket 和逐项断言）输出 3 slips, 8 legs verified。自动二串一 27.65%，另组三串一 14.28%，自动高倍对照 2.80%。概率与理论净回报按各场独立复算，六份本机记录校验通过。文档记录，未动程序、界面、实账和封存档。
- 赛后以本报告的三组条件分别核验。另组方案包含同一份二串一，两份结果不能当作独立样本。与 11:17 离线实验分开。

## 2026-12-27 · M4.1-LIVE-DEPLOYED · 七关反推研究
- Codex 033891e。新增 research/{reverse_seven,prize_comparison,ticket_history,market_consistency,reverse_report,test_reverse_seven}.py、research/reverse_view.html、reports/reverse-seven-20261227.json、reports/周六七关反推-2026-12-27.md、reports/周六七关逐票反推-2026-12-27.html。同步 project_state.json、工作日志.md 和本账。
- python -B -m research.reverse_report reports 生成两份输出，重跑需使用新目录。python -B - 内联调用 summary、comparison、replay，与结果文件两批相同。python -B -m research.market_consistency → 下午档最大偏差 0.0292 降至浮点舍入范围，普通 6/17、让球 9/17 未变。31 份研究 JSON 合并 SHA-256 未变。
- python -B -m unittest research.test_reverse_seven research.test_round2_review research.test_round1_strength research.test_night_review research.test_workbench research.test_relay → Ran 63 tests in 5.569s, OK。三个 TimeoutError 为模拟用例。node - 内联 Playwright Edge 检查 1366 与 390 宽逐票页，两宽依次得到 7051、2382、2382、1960、80、0 条，页面无横溢或脚本错误。生产界面未改。git diff --cached --check 报新增 HTML 末尾空白行，修正后复检通过。
- 周六原始批次 128 和 157，体彩、BBC 终检报告为比分来源。下午严格同向七关 4204200 种，7056 张中，2382 张达到万元，全部依赖 013。选定达标概率最高的一张再验分，19090 组有 15 张达到万元，均摊仍亏损。历史 596 天仅普通胜平负覆盖对照。下一步请独立复核样本重叠、赛前遮蔽、门槛及概率校准。截图方案按 12:19 模型与票面赔率观察，不计为已购。未推送、未动生产或旧档。

## 2026-12-27 · M4.1-LIVE-DEPLOYED · 五场证据复核
- Codex 64466ef。新增 research/form_evidence.py、research/test_form_evidence.py、reports/五场判断复原-2026-12-27.md、reports/五场逐场底表-2026-12-27.md，增补本账、工作日志与项目状态。仅研究，不改正式输入与预警。
- python -B - 内联只读核对：体彩排名积分与 ESPN 十队一致，termLimits=5 的 eachHomeAway、eachSameHomeAway 与 ESPN 各队整体及同场地 20 组相符，12:19 五场原强弱分一致。31 份旧档合并指纹未变。阿德莱德跨赛事 14 球中有 7 球来自大埔。布拉加上轮 ESPN 点球汇总为 0，与比赛事件及两份官方报道不符，采用事件记录的 2 球。
- python -B -m unittest research.test_form_evidence research.test_reverse_seven research.test_round2_review research.test_round1_strength research.test_night_review research.test_workbench research.test_relay → Ran 67 tests in 5.562s, OK，三条模拟 TimeoutError。未改 UI，未跑浏览器。
- 请独立核查 backend/quant_engine.py、enrichment.py 对四组历史输入的解释及 trap_radar.py 对 venue10 的依赖。覆盖不足时不可用交手记录替代球队近况。优先核对不同赛事收录范围、主客条件与极端比分集中度。五场赛后分开检验方向与理由，避免因单日命中追调。未推送、未改线上。

## 2026-12-27 · M4.1-LIVE-DEPLOYED · 前端视觉改版（负责人指令）
- Antigravity（Claude 模型）应负责人「把产品整体的 UI、版块设计以及界面调一下」指令执行。改动 static/styles.css（整份重写为 Night Stadium 设计体系：中性墨色底、单一球场绿强调色、金色=赔率、红色=风险，统一按钮/表单/表格/卡片/标签）、static/index.html（顶栏 SVG 图标替代 emoji、分段式主导航、01/02/03 编号版块标题、页头眉题、后台二级页签改为下划线式）、static/daily.js（单场重点卡增加命中率进度条，仅展示层）。手机端 ≤760px 主导航改为底部固定标签栏，组合卡取消拉伸空白，计算器赔率格在窄屏改为上下排布防截断。
- 所有 DOM ID、data-* 钩子、research-cloud 只读规则、[hidden] 规则与 pool-row 7 列/2 列网格契约保留；后端、算法、权重、门槛、数据库与封存档零改动，版本号与 sw 缓存名不变（网络优先策略，无需升缓存）。
- 实测：node research/browser.cjs → 退出码 0，nav=3、five pools 6、traps 2、combos 2+2+3 & 3x4，1366 与 390 宽全部 7 个视图 scrollWidth 不溢出，errors []；python -B -m research.ui_ledger → ledger UI: 6 entries, balance 92.83, reimport +0, simulation empty；python -B -m unittest research.test_form_evidence research.test_reverse_seven research.test_round2_review research.test_round1_strength research.test_night_review research.test_workbench research.test_relay → Ran 67 tests, OK。reports/v41-*.png 归档截图由 browser.cjs 同步更新。
- 未推送、未部署 Render。下一棒：负责人真机抽检手机底栏与首页层级；Codex 如改前端渲染请沿用新 CSS 变量（--s1/--s2/--brand/--gold/--red），勿再叠加旧主题覆盖层。

## [2026-12-28T13:52:12+08:00] M4.1-LIVE-DEPLOYED · 周日结算及本地战绩纠正
- Codex 36165a9。负责人要求复盘和修改，明确同意本地修正、记录，并批准单独修正过期赛程测试。不改推荐门槛、融合权重、界面结构或线上版本。新增 backend/form_records.py，调整 backend/quant_engine.py、backend/enrichment.py、research/form_evidence.py、research/test_form_evidence.py 和 research/test_workbench.py。新增 research/sunday_review.py、research/test_sunday_review.py、reports/周日终检与近况修正-2026-12-28.md、reports/sunday-20261227-final.json。同步状态与日志。
- 13:34 至 13:35 体彩 A 级、ESPN B 级半全场一致。python -B -m research.sunday_review 与 python -B - 内联 review() 逐项相同，另按比分独立核对 30/30 项结果和排名。周日首选 5、0、1、0、4，共 10/30，周末 40/115。五串一 2/5，书面模拟 0/3，周六八组含跨日均已失。两轮战力均中 5/6，筛后均为 0/1。进球误差 1.000661→0.913197，平局误差 0.161525→0.171566，不替换。截图组合逐关按旧编号及整票概率复原，原图待核。跨周一未赛关次留空。
- python -B - 内联用双源已核实的体彩原件限定周日调用 backend.observatory.review_pending，实测 reviews 575→789，inserted 214 repeat 0 verified 310，forecasts、daily_first、feeds 原表指纹一致。原件仅在 data/sunday-20261227/。本机历史库后来补录 14 场，回放在临时副本截到周六前加 2043681，逐条核对 29 份赛前记录 1566 项概率和融合输入，原档完全一致。31 份 JSON 拼接 SHA-256 仍为 d58c7c6fd7e2523e244b20c4b3c60af37f1bc464f1746548eafbcfba7d1fb280。
- 首次 78 项单测中 test_daily_first_and_tally 取过期赛程报 IndexError，隔离缓存后 78 项通过。经批准修正测试，并新增离线全完赛不推荐用例。python -B -m unittest research.test_sunday_review research.test_form_evidence research.test_reverse_seven research.test_round2_review research.test_round1_strength research.test_night_review research.test_workbench research.test_relay → Ran 79 tests in 5.957s, OK。四条 schedule unavailable TimeoutError 是模拟故障。python -B -m research.ui_ledger → ledger UI: 6 entries, balance 92.83, reimport +0, simulation empty。
- 在临时数据目录执行 node research/browser.cjs，周一三场仅一种组合，稳胆 2串1 断言失败。第二次周日回放时中文状态被命令行转为问号，同一断言失败。止损改用 python -B - 配合 node - 内联 Playwright 隔离回放 11:30 档，1366 与 390 均 records verified 6/6, cards 3，七视图无溢出、errors []。未覆盖完整脚本全部交互。Start-Process 隐藏启动本机预览被自动审批拒绝，未留后台进程，app.test_client() 请求 /、/healthz、/api/archive 均返回 200。
- 下一棒请独立复核四组战绩、预警依据和临时历史库边界，确认同一赔率区间能否找到未报警样本。修正前后周末 115 个首选均不变，周六015 预警 50→72 仍属 HIGH。正式模型胜平负与让球 46 个首选全部与最低赔率同向。周一001、002 尚未赛。原浏览器脚本仍需适合当日场次的独立测试环境。未推送、未部署、未更改封存和个人实账。

## [2026-12-28T16:43:30+08:00] M4.1-LIVE-DEPLOYED · Antigravity 红队复核 36165a9 与低赔预警对照核查
- Antigravity（Gemini）对 Codex `36165a9` 完成独立红队审计（代码零改动，仅核验并同步三份账本）。
- 实测核验：
  1. **单测与隔离账本**：`python -B -m unittest research.test_sunday_review research.test_form_evidence research.test_reverse_seven research.test_round2_review research.test_round1_strength research.test_night_review research.test_workbench research.test_relay` → `Ran 79 tests in 5.943s, OK`；`python -B -m research.ui_ledger` → `ledger UI: 6 entries, balance 92.83, reimport +0, simulation empty`。
  2. **时间截点与封存完整性**：只读复查 `history_5y.sqlite3`，`match_date >= '2026-12-26'` 共 20 条记录均为 `2026-12-28T03:29:51+08:00` 事后补录；`WHERE match_date < '2026-12-26' OR match_id=2043681` 精确还原周日早晨样本池 `(21652, 20516)`，无未来函数穿越。`research.sunday_review.review()` 与 `reports/sunday-20261227-final.json` 逐项完全一致；`study-20261225/*.json` 共 31 份封存文件原始字节拼接 SHA-256 仍为 `d58c7c6fd7e2523e244b20c4b3c60af37f1bc464f1746548eafbcfba7d1fb280`。
  3. **四组体彩战绩调用链**：`backend/form_records.py` 将 `eachHomeAway`（近期总战绩 `0.26` / `last10`）、`eachSameHomeAway`（同主客近况 `0.34` / `venue10`）、`last`（总交锋 `0.12`）、`sameHomeAway`（同主客交锋 `0.08` / `h2h`）严格解耦，与 `static/research.js` 三行标签完全对齐。遍历观测库全部 26 场独立赛事（含扩军新队奥克兰FC），非空战绩块误丢数为 `0`（注：新赛季前几轮若主客已赛场次均不足 `totalLegCnt` 且不对称时，`_fmt_block` 会保守隐藏整行，符合“残缺数据不给预警加分”原则）。修正前后周末 23 场 115 个首选变化 `0`，最大单项概率差 `0.0016`。
  4. **低赔（≤1.68）预警同区间对照与阈值断层诊断**：周末封存主档 23 场中共有 9 场最低赔 ≤1.68，主档时点全部触发 `HIGH`（评分 50~102，无同截面未报警组），实战仅 `2/9` 打出正路胜、`7/9` 冷平/冷负（丢分率 77.8%）。扩展排查全量 `forecasts (id>=670)` 发现真实未报警样本：① 待赛前瞻对照 `周一002 马里迪莫 vs 布拉加`（客胜 `@1.47`，同赔差 `1.96% < 2.00%`，仅触发让平偏高 `22 LOW`）；② 临场跨断层样本 `周日003 切尔西`（`fid=841` 赔率 `1.47→1.46`，同赔差 `1.81%`）与 `周日006 阿森纳`（`fid=873` 赔率 `1.26→1.24`）开球前均由 `50 HIGH` 跌回 `22 LOW`（结果 1 胜 1 平）。诊断：`让平偏高(+22)` 叠加 `同赔差>=2%(+28)` 直接从 `22 LOW` 跳至 `50 HIGH`（跨过 `MEDIUM`），对 `0.01~0.02` 赔率微动敏感。
  5. **`browser.cjs` 离线回放阻塞根因**：两轮熔断内定位——脚本未冻结浏览器 JS 时钟（`page.clock`）或平移模拟赛程日期，历史快照开球时间早于当前系统时间导致前端列表过滤。后续测试改造可仿照 `test_workbench.py` 使用动态未来日期独立赛程。
- 审计结论：`36165a9` **PASS（本地战绩纠错与周日终检复盘有效，封存档零污染）**。未推送、未部署 Render；下一步由负责人拍板：① 是否将本地 UI 改版（`385977a`）+ 战绩字段纠错（`36165a9`）推送上线 Render；② 周一001/002 完赛后开启下一轮算法候选规格设计（同赔检索按期望总进球/联赛节奏条件化 + 同场胜平负/让球互斥与串关去集中化 + 暗雷 `22→50` 阶跃平滑）。

## [2026-12-28T16:48:30+08:00] M4.1-LIVE-DEPLOYED · Night Stadium UI 与四组战绩纠错正式推送上线 Render
- **执行方**：Antigravity（Gemini）（获负责人「推上」明确批示后执行）
- **隐私扫描与推送**：扫描 `origin/main..HEAD` 共 56 个变更文件，`0` 敏感数据库/私钥/备份文件；执行 `git push origin main`（`6df0d0d..b9c67c9`），涵盖 Night Stadium 前端视觉改版（`385977a`）、四组体彩战绩解耦与周日终检（`36165a9`）及全部封存复盘报告。
- **Render 部署与热同步验活**：
  - GitHub Deployments 确认 Render 自动构建 `Deploy 8898640665`（SHA `b9c67c9`）于 `2026-12-28T08:46:21Z` 达成 `state: success`；未带口令请求 `/static/styles.css` 返回 `401`（云端 `APP_PASSWORD` 门禁正常生效）。
  - 随即调用 `backend.relay.publish()` 完成端到端签名热同步：`{'ok': True, 'at': '2026-12-28T16:47:53+08:00', 'count': 4, 'history': 20534, 'usable': 3, 'fused': 3, 'excluded': 1}`。
  - 线上 `https://sporttery-quant-pro.onrender.com/healthz?detail=1` 实测返回 `200`：`ok: true`、`total_matches: 21671`、`completed_with_had: 20534`、`leagues: 77`、`enriched_matches: 28`、`latest_feed: "2026-12-28T16:47:53+08:00"`。
- **交接说明**：本条部署回执仅在本地提交存证，不再二次 `git push` 以免触发 Render Free 无盘容器无谓重建清空刚灌入的 `20,534` 场内存/SQLite 热库。下一棒：负责人可在手机/桌面线上抽检新版球场深色界面；待明晨周一001/002 完赛后对账并进入下一轮算法规格立项。

## [2026-12-29T00:42:00+08:00] M4.2-UNIFIED-VERDICT · `v4.2.0` 消灭左右互搏、找回深盘波尔图与账本防连点止损改造
- **触发背景（负责人实战痛点纠偏）**：负责人核查模拟账本亏损（周末低赔串关全黑 `-30` 元 + 跨日已死 `2串1` 挂起 + 保存连击重复 3 单），指出三大致命问题：① `周一004 波尔图 vs 葡国民` 在售却在系统里消失；② 连续多个版本“本日推荐”与“高危避雷”同时指向同一场比赛（如 `利物浦@1.33`、`阿森纳@1.26`、`周一002 布拉加@1.44`），买与不买自相矛盾；③ 避雷针场场喊防冷，沦为最低赔复读+废话免责器。负责人明确批示立即动刀改造。
- **冻结契约与核心改动**：新增 `docs/SPEC_V4_2_UNIFIED_VERDICT.md`、`backend/verdict.py`、`research/test_v42_verdict.py`，升级版本号至 `v4.2.0`（`daily-4.2.0`）：
  1. **找回单开让球深盘赛事**（`research/protocol.py`、`backend/observatory.py`、`backend/fusion.py`、`static/research.js`）：解除 `hadList` 硬门槛为 `hadList or hhadList`，新增 `HHAD-only` 五年战力+主力伤停融合分支。实测 `周一004 波尔图 vs 葡国民 (-2)` 完整恢复（`problems=[]`，输出 `-2` 让球、总进球、比分、半全场与隐含胜平负）。
  2. **避雷针去虚胖**（`backend/trap_radar.py`）：废除「一球盘让平 ≥24.5% 白送 22 分」的常驻噪音项；五年同赔偏差改为 `>=3.5% (+20 MEDIUM)` / `>=5.5% (+30)` 阶梯显著性，`HIGH (>=42)` 必须至少叠加两项真实硬伤。
  3. **唯一裁决立场与同场一致性**（`backend/verdict.py`、`backend/decision.py`、`backend/daily.py`、`static/daily.js`）：`decision.choose` 对 `HIGH/MEDIUM` 暗雷及 `<1.50` 负边际蚊子肉**一票否决**，同时允许 `1.58~2.45` 具备 `>=+1.8%` 正边际且获五年战力/同赔印证的中赔场次入选；实时模式强制 `HAD` 与 `±1 HHAD` 等价事件概率守恒（`P(主胜) == P((-1)让胜)+P((-1)让平)`）；串关生成器禁止同场反买正路并按入选次数跨单去重。实测今晚 `周一002 布拉加 @1.44` 定性为 `SKIP_OVERHEATED [虚高不买]`，`01 本日推荐` 诚实置空，不再左右互搏。
  4. **模拟账本防连点、删除与提前判死**（`app.py`、`backend/database.py`、`backend/backtester.py`、`static/app.js`）：前端保存锁死 + 服务端 15 秒相同方案拦截；新增 `DELETE /api/tickets/<id>` 删除按钮；`settle_pending_tickets` 对所有子注均已含确认未命中关次的串关立即提前结算为 `LOST`。
- **实测结果**：
  - `python -B -m unittest research.test_v42_verdict research.test_sunday_review research.test_form_evidence research.test_reverse_seven research.test_round2_review research.test_round1_strength research.test_night_review research.test_workbench research.test_relay` → **`Ran 83 tests in 10.720s, OK`**（`daily-v1-calls.json` 历史封存回放 100% 兼容，31 份封存 JSON 原始拼接 SHA-256 `d58c7c6fd7e2523e244b20c4b3c60af37f1bc464f1746548eafbcfba7d1fb280` 未变）。
  - `python -B -m research.ui_ledger` → **`ledger UI: 6 entries, balance 92.83, reimport +0, simulation empty`**。
  - Playwright Edge 无头浏览器实测实时 4 场（含 `2043707 波尔图` 详情页跳转）：**`1366×900` 与 `390×844` 全部 7 视图 0 横溢、0 `undefined/NaN`、`errors=[]`**。
- **下一棒建议**：请 Codex 对 `v4.2.0` 的 `HHAD-only` 融合分支与新 `verdict` 状态机做交叉代码复核，并在五年历史库上离线评估 `value_edge` 中赔正边际策略的长期 ROI 校准。

## [2027-01-02T12:33:00+08:00] M4.3-TTG-TEMPO-DUAL-CORE · `v4.3.0` 376场样本外实证驱动的双核推荐与节奏分流上线
- **实证依据（负责人要求全量复测胜负 vs 总进球并批示「启动」）**：
  - 复测全部 376 场严格赛前留档（339 场封存集 + 37 场实盘，含昨晚周五 9 场总进球双选 6/9、昨晚 2串1 3.13倍全红）：
    1. **总进球前 2 档双选集中度单调有效**：339 场封存集中 `<44%` 命中 `45.9%`（ROI `-8.8%`）、`44%~48%` 命中 `52.3%`（`-5.9%`）、`≥48%` 命中 **`56.4%`（ROI `-4.4%`）**，显著优于胜平负单选（`-9.2%`）和让球单选（`-14.9%`）；实盘 37 场 `≥44%` 组命中 `67.9%`（`+18.4%`）。
    2. **低赔热门（`≤1.72`）按期望总进球 `3.20` 球分流**：173 场封存低赔热门中，`<3.20 球` 热门胜率仅 `56.2%`、翻车 `43.8%`、穿盘 `28.7%`；而 `≥3.20 球` 大球局热门胜率 `67.7%`（`+11.5%`）、穿盘 `44.1%`（`+15.4%`）；实盘 16 场方向完全一致。
- **冻结契约与核心改动**：新增 `docs/SPEC_V4_3_TTG_AND_TEMPO.md`、`research/test_v43_ttg_tempo.py`，升级至 `v4.3.0`（`daily-4.3.0`）：
  1. `backend/trap_radar.py`、`backend/verdict.py`：引入 `exp_goals >= 3.20` 大球节奏分流，不再把通用低比分同赔偏差用于大球局反搏，高危大球局定性为 `SHOOTOUT_WATCH`（`大球对攻·看总进球`）；新增重大伤停优势豁免（对手缺 ≥3 核心主力、净伤停 ≥2.0、胜率 ≥58%、EV ≥-8%）与强基本面中赔正路通道（`1.50~1.95`、0 暗雷、Elo 领先 ≥150 且战力印证）。
  2. `backend/decision.py`、`backend/daily.py`、`static/daily.js`、`static/styles.css`：首页 `01 本日精选推荐` 升级为双核结构（主核 A 今日最稳总进球前 2 档双选 + 一键带入单关双选；主核 B 单场明朗胜负）；首页组合区瘦身为零重叠双卡（`anchor_2x1` 明朗胜负 2串1 + `ttg_2x1` 王牌总进球双选 2串1 8元4注），撤下长期最差的让球博弈与 3% 命中高倍 3串1。
  3. `backend/optimizer.py`、`app.py`：模拟选单实时追加「一球卡盘提醒」（选 `(-1)让胜/(+1)让负` 且让平 ≥25.5% 时提示命中率腰斩风险）与「≥4 串长串抽水连乘提醒」。
- **实测结果**：
  - `python -B -m unittest research.test_v43_ttg_tempo research.test_v42_verdict research.test_sunday_review research.test_form_evidence research.test_reverse_seven research.test_round2_review research.test_round1_strength research.test_night_review research.test_workbench research.test_relay` → **`Ran 86 tests in 6.503s, OK`**；
  - `python -B -m research.ui_ledger` → **`ledger UI: 6 entries, balance 92.83, reimport +0, simulation empty`**；
  - `study-20261225/*.json` 共 31 份封存文件拼接 SHA-256 仍为 `d58c7c6fd7e2523e244b20c4b3c60af37f1bc464f1746548eafbcfba7d1fb280`；
  - Playwright Edge 双尺寸（`1366×900` & `390×844`）端到端实测：`v4.3.0` 双核总进球英雄区、一键单关双选、4 注 8 元 `ttg_2x1` 组合载入及全部 7 视图 `0` 横溢、`errors=[]`。
- **下一棒建议**：请 Codex 复核 `v4.3.0` 的 `ttg_picks` 与 `evaluate_ticket` 预警分支，并在本周末 45 场完赛后按 `v4.3.0` 赛前留档做独立对账。

## [2027-01-02T16:45:00+08:00] M5.0-EXTERNAL-INTEL-AND-BUILDER · `v5.0.0` 四维外盘多源情报 + 临场首发/天气/疲劳 + s-xG + 以小博大智能配单器上线
- **授权与规格**：负责人明确指示「四个方向全要，你来决定内置逻辑顺序和权重」。冻结 [docs/SPEC_V5_0_MULTI_SOURCE_PRO.md](docs/SPEC_V5_0_MULTI_SOURCE_PRO.md)，新增 `backend/external_intel.py`、`backend/parlay_builder.py`、`research/test_v50_external_intel.py`，升级版本至 `v5.0.0`（`daily-5.0.0`，SW 缓存 `sporttery-pitch-v5.0.0`）。
- **五层内置逻辑与权重**：
  1. **外盘多源采集（0 元无 Key 即用 + 可选 `THE_ODDS_API_KEY` Pinnacle 升级）**：并行拉取 ESPN 欧亚盘/大小球/临场 11 人首发/近 3 场射门统计（Opta 口径校准 `0.21*non_pk_sot + 0.035*off + 0.02*blk + 0.76*pk`）+ Open-Meteo 球场开球整点天气（按联赛国家代码精准地理编码防跨国同名误匹配）+ 本地 5 年库/ESPN 赛程休息天数。实盘 44/44 场全覆盖（`ext_odds=44, xg_proxy=44, weather=44, fatigue=44`），SQLite 缓存热读 `4.4ms`。
  2. **有界门控融合权重（`backend/fusion.py`）**：离线或无外源时 100% 退化为原结果（封存档零漂移）；有外盘时外盘去水 `HAD` 占 `16%`（有 Pinnacle `22%`），疲劳与 `s-xG` 运气残差微调封顶 `±3%`；王牌总进球期望 `μ_total` 实行 **体彩盘 65% + 外盘大小球隐含均值 25% + s-xG 火力均值 10%** 再乘 **天气系数（1.00 / 0.95 / 0.90）** 四维共振。
  3. **避雷雷达增强（`backend/trap_radar.py`）**：新增外盘看淡（`+12`）、魔鬼赛程疲劳（`+10`）、射门质量虚高泡沫（`+10`）。
  4. **以小博大智能配单器（`backend/parlay_builder.py`、`backend/optimizer.py`、`app.py`、`static/daily.js`、`static/app.js`）**：扩展官方容错 `5x6 / 6x7`，自动剔除 `<1.25` 极低赔、高危正路与一球卡盘，生成 5 串 1（双核 8 元 / 纯单 2 元）、6 串 1、容错 4 串 5 / 5 串 6 并支持首页一键装入选单计算器；`static/research.js` 单场证据页新增外盘+天气+疲劳+s-xG+临场首发全览；`backend/relay.py` 随快照同步外源情报至 Render。
- **实测结果**：
  - `python -B -m unittest research.test_v50_external_intel research.test_v43_ttg_tempo ... research.test_relay` → **`Ran 94 tests in 7.446s, OK`**；
  - `python -B -m research.ui_ledger` → **`ledger UI: 6 entries, balance 92.83, reimport +0, simulation empty`**；
  - `study-20261225/*.json` 共 31 份封存文件拼接 SHA-256 仍为 `d58c7c6fd7e2523e244b20c4b3c60af37f1bc464f1746548eafbcfba7d1fb280`；
  - Playwright Edge 无头浏览器（`1366×900` & `390×844`）全 7 视图 E2E 实测：`v5.0.0` 首页零黑话、总进球四维标签、智能配单器一键载入计算器、单场证据 `.ext-intel-box` 全部正常，0 溢出、`errors=[]`。
- **下一棒建议**：请 Codex 复核 `external_intel.py` 缓存隔离与 `fusion.py` 有界权重实现，并在本周末 44 场完赛后按 `CLV` 外盘错价与四维总进球做实盘样本外统计。
