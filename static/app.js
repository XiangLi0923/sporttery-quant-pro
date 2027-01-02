const state = {
  dashboard: null,
  matchesMap: {},
  slip: [], // array of option objects
  passTypes: [],
  multiple: 1,
  radarPool: "ALL",
  openDrawers: new Set(),
  modalMatchId: null,
};

const POOL_NAMES = {
  HAD: "胜平负",
  HHAD: "让球",
  TTG: "总进球",
  CRS: "比分",
  HAFU: "半全场",
};

const PASS_OPTIONS_BY_COUNT = {
  1: ["1x1"],
  2: ["2x1", "1x1"],
  3: ["3x1", "3x3", "3x4", "2x1"],
  4: ["4x1", "4x4", "4x5", "4x6", "4x11", "3x1", "2x1"],
  5: ["5x1", "5x6", "5x5", "4x1", "3x1", "2x1"],
  6: ["6x1", "6x7", "6x6", "5x1", "4x1", "3x1"],
  7: ["7x1", "6x1", "5x1"],
  8: ["8x1", "7x1", "6x1"],
};

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => el.classList.remove("show"), 3200);
}

async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const data = await res.json();
  if (!res.ok || data.ok === false) {
    throw new Error(data.error || `请求失败 (${res.status})`);
  }
  return data;
}

function pct(v, digits = 1) {
  return `${(Number(v || 0) * 100).toFixed(digits)}%`;
}

// 成对展示的百分比仅舍入一次，保证视图中的两项相加为 100.0%。
function missPct(hit) {
  return (100 - parseFloat(pct(hit))).toFixed(1) + "%";
}

function evBadgeHtml(ev) {
  const val = Number(ev || 0) * 100;
  const cls = val >= 1.5 ? "ev-pos" : val >= -4 ? "ev-mid" : "ev-neg";
  return `<span class="ev-chip ${cls}">${val >= 0 ? "+" : ""}${val.toFixed(1)}%</span>`;
}

// ============================================================
// INIT & NAVIGATION + PWA MOBILE APP INSTALL
// ============================================================
let deferredPwaPrompt = null;
window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  deferredPwaPrompt = e;
  const btn = document.getElementById("btnInstallApp");
  if (btn) btn.classList.add("pwa-ready");
});

document.addEventListener("DOMContentLoaded", () => {
  bindEvents();
  loadDashboard(false);
  if ("serviceWorker" in navigator && (location.protocol === "https:" || location.port === "5058")) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
  setInterval(() => {
    const m=state.dashboard?.meta;
    if(!m?.relay || document.hidden || !$("tab-plans").classList.contains("active") ||
       $("btnRefresh").disabled || state.slip.length) return;
    if(m.status==="离线" || Date.now()-Date.parse(m.last_update_time)>240000) loadDashboard(false);
  },30000);
});

function activatePanel(nav, target) {
  for (const button of $(nav).querySelectorAll("[data-tab]")) {
    const active = button.dataset.tab === target;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
    $("tab-" + button.dataset.tab).classList.toggle("active", active);
  }
}

function openTab(target) {
  const main = ["plans", "calculator", "backoffice"];
  const sub = ["scout", "backtest", "ledger", "settings", "personal"];
  if (!main.includes(target) && !sub.includes(target)) return;
  const top = sub.includes(target) ? "backoffice" : target;
  activatePanel("mainNav", top);
  if (top !== "backoffice") return;

  let page = target === "backoffice"
    ? $("backofficeNav").querySelector(".active")?.dataset.tab || "scout" : target;
  if (document.body.classList.contains("research-cloud") && ["personal", "ledger"].includes(page)) {
    page = "scout";
  }
  activatePanel("backofficeNav", page);
  if (page === "backtest") { loadReport(); loadArchive(); }
  if (page === "ledger") loadLedger();
  if (page === "personal") loadPersonal();
}

function bindEvents() {
  // 默认只读，等赛程响应确认本机模式再开放写入控件。
  document.querySelectorAll("#tab-settings :is(input,select,button)").forEach(el => el.disabled=true);
  for (const btn of document.querySelectorAll("#mainNav [data-tab], #backofficeNav [data-tab]")) {
    btn.addEventListener("click", () => openTab(btn.dataset.tab));
  }

  document.getElementById("btnRefresh").addEventListener("click", () => loadDashboard(true));
  const installBtn = document.getElementById("btnInstallApp");
  if (installBtn) {
    installBtn.addEventListener("click", async () => {
      if (deferredPwaPrompt) {
        deferredPwaPrompt.prompt();
        const choice = await deferredPwaPrompt.userChoice.catch(() => null);
        if (choice?.outcome === "accepted") toast("⚽ 已开始安装绿茵智策到主屏幕！");
        deferredPwaPrompt = null;
      } else if (window.matchMedia("(display-mode: standalone)").matches) {
        toast("⚽ 当前已在独立 App 模式运行！");
      } else {
        toast("📲 手机端请点浏览器「分享 / ⋮菜单」→「添加到主屏幕」，即可生成绿茵App图标全屏运行！");
      }
    });
  }

  ["matchSearch", "leagueFilter", "dateFilter", "onlyPositiveEv"].forEach((id) => {
    document.getElementById(id).addEventListener("input", renderCalculatorMatches);
    document.getElementById(id).addEventListener("change", renderCalculatorMatches);
  });

  document.getElementById("btnClearSlip").addEventListener("click", () => {
    state.slip = [];
    state.passTypes = [];
    renderSlip();
    renderCalculatorMatches();
  });

  document.getElementById("multMinus").addEventListener("click", () => {
    state.multiple = Math.max(1, state.multiple - 1);
    document.getElementById("slipMultiple").value = state.multiple;
    evaluateSlip();
  });
  document.getElementById("multPlus").addEventListener("click", () => {
    state.multiple = Math.min(9999, state.multiple + 1);
    document.getElementById("slipMultiple").value = state.multiple;
    evaluateSlip();
  });
  document.getElementById("slipMultiple").addEventListener("input", (e) => {
    state.multiple = Math.max(1, parseInt(e.target.value || "1", 10));
    evaluateSlip();
  });

  document.getElementById("btnSaveTicket").addEventListener("click", saveCurrentSlipTicket);
  document.getElementById("btnSettleTickets").addEventListener("click", settleTickets);
  document.getElementById("btnSaveConfig").addEventListener("click", saveConfig);
  document.getElementById("btnResetConfig").addEventListener("click", resetConfig);
  [
    "w_market", "w_same_odds", "w_strength_5y", "w_poisson", "w_form", "w_odds_move", "w_intel",
    "dc_rho", "home_advantage", "ht_goal_share",
  ].forEach((key) => {
    const el = document.getElementById(`cfg_${key}`);
    el.addEventListener("input", () => {
      document.getElementById(`val_${key}`).textContent = Number(el.value).toFixed(2);
    });
  });
}

// ============================================================
// LOAD DASHBOARD
// ============================================================
async function loadDashboard(forceRefresh = false) {
  const btn = document.getElementById("btnRefresh");
  btn.disabled = true;
  btn.textContent = "⏳ 同步体彩数据...";
  try {
    const data = await api(`/api/dashboard?refresh=${forceRefresh ? "1" : "0"}`);
    if(state.slip.length){state.slip=[];state.passTypes=[];toast("数据已更新，模拟选单已清空，请核对后重选")}
    state.dashboard = data;
    state.matchesMap = {};
    (data.matches || []).forEach((m) => {
      state.matchesMap[m.match_id] = m;
    });

    showDashboard(data);
    startDaily(data);
    populateFilters();
    populateSettingsForm(data.config);
    renderCalculatorMatches();
    renderSlip();
  } catch (err) {
    state.dashboard=null;state.matchesMap={};
    state.slip=[];state.passTypes=[];renderSlip();
    pausePlans("无法核对最新数据，请刷新赛程。");
    for(const id of ["scoutDay","skipped","excluded"]) $(id).replaceChildren();
    $("day").replaceChildren();$("futureStats").textContent="本次无法读取跟踪结果";
    $("syncNotice").hidden=true;
    clearTimeout(dailyTimer);
    $("fixtures").textContent="暂无可用赛程";$("detail").textContent="加载失败，旧数据已隐藏";$("matchCardsList").textContent="数据不可用";$("summary").replaceChildren();
    document.getElementById("lastUpdateText").textContent="暂未更新";
    toast(err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "刷新赛程";
  }
}

function populateFilters() {
  const matches = state.dashboard.matches || [];
  const leagues = [...new Set(matches.map((m) => m.league))].sort();
  const dates = [...new Set(matches.map((m) => m.business_date))].sort();

  const lf = document.getElementById("leagueFilter");
  const curL = lf.value;
  lf.innerHTML = `<option value="">全部联赛 (${leagues.length})</option>` +
    leagues.map((l) => `<option value="${esc(l)}">${esc(l)}</option>`).join("");
  lf.value = curL;

  const df = document.getElementById("dateFilter");
  const curD = df.value;
  df.innerHTML = `<option value="">全部竞彩日 (${dates.length})</option>` +
    dates.map((d) => `<option value="${d}">${d}</option>`).join("");
  df.value = curD;
}

function isSelected(matchId, pool, code) {
  return state.slip.some((x) => x.match_id === matchId && x.pool === pool && x.code === code);
}

window.toggleOption = function (opt) {
  const idx = state.slip.findIndex(
    (x) => x.match_id === opt.match_id && x.pool === opt.pool && x.code === opt.code
  );
  if (idx >= 0) {
    state.slip.splice(idx, 1);
  } else {
    state.slip.push(opt);
  }
  syncDefaultPassTypes();
  renderCalculatorMatches();

  renderSlip();
};

function syncDefaultPassTypes() {
  const uniqueMatches = new Set(state.slip.map((x) => x.match_id)).size;
  const allowed = PASS_OPTIONS_BY_COUNT[Math.min(8, uniqueMatches)] || [];
  state.passTypes = state.passTypes.filter((pt) => allowed.includes(pt));
  if (!state.passTypes.length && allowed.length) {
    state.passTypes = [allowed[0]];
  }
}

function renderCalculatorMatches() {
  if (!state.dashboard) return;
  const q = (document.getElementById("matchSearch").value || "").trim().toLowerCase();
  const league = document.getElementById("leagueFilter").value;
  const date = document.getElementById("dateFilter").value;
  const onlyPos = document.getElementById("onlyPositiveEv").checked;

  const filtered = (state.dashboard.matches || []).filter((m) => {
    if (league && m.league !== league) return false;
    if (date && m.business_date !== date) return false;
    if (q) {
      const hay = [m.match_num,m.league,m.home_team,m.away_team].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    if (onlyPos) {
      const hasPos = Object.values(m.analysis.pools).some((arr) => arr.some((o) => o.ev > 0));
      if (!hasPos) return false;
    }
    return true;
  });

  document.getElementById("matchCountSummary").textContent = `显示 ${filtered.length} / ${state.dashboard.matches.length} 场`;

  const wrap = document.getElementById("matchCardsList");
  if (!filtered.length) {
    wrap.innerHTML = `<div class="loading-box">没有符合筛选条件的比赛</div>`;
    return;
  }

  wrap.innerHTML = filtered
    .map((m) => {
      const a = m.analysis;
      const hadByCode = Object.fromEntries((a.pools.HAD || []).map((x) => [x.code, x]));
      const hhadByCode = Object.fromEntries((a.pools.HHAD || []).map((x) => [x.code, x]));
      const isSingle = (m.pool_flags.HAD && m.pool_flags.HAD.single) || (m.pool_flags.HHAD && m.pool_flags.HHAD.single);
      const drawerOpen = state.openDrawers.has(m.match_id);

      const renderMainCell = (opt, fallbackLbl) => {
        if (!opt) {
          return `<div class="odd-cell" style="opacity:0.35;cursor:default;"><span class="odd-lbl">${fallbackLbl}</span><span class="odd-sub">未开售</span></div>`;
        }
        const sel = isSelected(opt.match_id, opt.pool, opt.code);
        const hi = "";
        return `
          <button class="odd-cell ${hi} ${sel ? "selected" : ""}"
            data-option="${esc(JSON.stringify(opt))}">
            <div class="odd-cell-top">
              <span class="odd-lbl">${opt.label}</span>
              <span class="odd-val">${opt.odds.toFixed(2)}</span>
            </div>
            <div class="odd-sub">
              <span>率 ${pct(opt.model_prob, 0)}</span>
              <span>EV ${opt.ev >= 0 ? "+" : ""}${(opt.ev * 100).toFixed(1)}%</span>
            </div>
          </button>`;
      };

      const renderSmallCell = (opt) => {
        const sel = isSelected(opt.match_id, opt.pool, opt.code);
        const hi = "";
        return `
          <button class="odd-cell ${hi} ${sel ? "selected" : ""}"
            data-option="${esc(JSON.stringify(opt))}">
            <div class="odd-cell-top">
              <span class="odd-lbl">${opt.label}</span>
              <span class="odd-val" style="font-size:12.5px;">${opt.odds.toFixed(2)}</span>
            </div>
            <div class="odd-sub">
              <span>${pct(opt.model_prob, 1)}</span>
              <span>${opt.ev >= 0 ? "+" : ""}${(opt.ev * 100).toFixed(0)}%</span>
            </div>
          </button>`;
      };

      const glineCls = m.goal_line < 0 ? "neg" : m.goal_line > 0 ? "pos" : "";
      const vPill = m.verdict ? `<span class="stance-pill stance-${esc(m.verdict.tone || "skip")}">${esc(m.verdict.badge)}</span>` : "";

      return `
        <div class="match-card">
          <div class="match-top">
            <div class="match-meta-left">
              <span class="match-num">${esc(m.match_num)}</span>
              <span class="league-tag" style="background:#${m.league_color}">${esc(m.league)}</span>
              <span class="muted small">${m.match_date} ${m.match_time.slice(0, 5)}</span>
              ${isSingle ? `<span class="single-badge">单关</span>` : ""}
              ${vPill}
              ${(a.signals || []).map((s) => `<span class="signal-tag">${s}</span>`).join("")}
            </div>
            <button class="btn btn-ghost btn-xs" data-info="${m.match_id}">查看证据与分布</button>
          </div>

          <div class="match-main-row">
            <div class="teams-box">
              <div class="teams-vs">
                <span>${esc(m.home_team)}<span class="rank-sup">${m.home_rank ? "[" + m.home_rank + "]" : ""}</span></span>
                <span class="muted" style="font-size:12px;">VS</span>
                <span>${esc(m.away_team)}<span class="rank-sup">${m.away_rank ? "[" + m.away_rank + "]" : ""}</span></span>
              </div>
              <div class="lambda-bar">
                <span>期望进球: <strong>${a.lambda_home.toFixed(2)} : ${a.lambda_away.toFixed(2)}</strong></span>
                <span>稳定度: <strong>${a.match_stability}</strong></span>
              </div>
              <div class="muted small">
                预测比分: ${(a.top_scores || []).slice(0, 3).map((s) => `${s.label}(${pct(s.model_prob, 0)})`).join(" / ")}
              </div>
            </div>

            <div class="odds-rows">
              <div class="odds-row">
                <div class="line-badge"><span>0</span><small>胜平负</small></div>
                ${renderMainCell(hadByCode.H, "主胜")}
                ${renderMainCell(hadByCode.D, "平局")}
                ${renderMainCell(hadByCode.A, "客胜")}
              </div>
              <div class="odds-row">
                <div class="line-badge ${glineCls}"><span>${m.goal_line_str}</span><small>让球</small></div>
                ${renderMainCell(hhadByCode.H, "让胜")}
                ${renderMainCell(hhadByCode.D, "让平")}
                ${renderMainCell(hhadByCode.A, "让负")}
              </div>
            </div>
          </div>

          <div class="match-footer">
            <div class="small">
            </div>
            <button class="btn btn-ghost btn-xs" data-drawer="${m.match_id}">
              ${drawerOpen ? "▲ 收起总进球 / 比分 / 半全场" : "▼ 展开总进球 / 比分 / 半全场 (全5玩法)"}
            </button>
          </div>

          <div class="extra-pools-drawer ${drawerOpen ? "open" : ""}">
            <div>
              <div class="pool-block-title">总进球 (TTG · 返还率 ${pct(a.return_rates.TTG)})</div>
              <div class="grid-ttg">${(a.pools.TTG || []).slice().sort((x, y) => x.code.localeCompare(y.code)).map(renderSmallCell).join("")}</div>
            </div>
            <div>
              <div class="pool-block-title">半全场 (HAFU · 返还率 ${pct(a.return_rates.HAFU)})</div>
              <div class="grid-hafu">${(a.pools.HAFU || []).map(renderSmallCell).join("")}</div>
            </div>
            <div>
              <div class="pool-block-title">全场比分 (CRS · 返还率 ${pct(a.return_rates.CRS)} · 按模型概率排序展示全部31项)</div>
              <div class="grid-crs">${(a.pools.CRS || []).slice().sort((x, y) => y.model_prob - x.model_prob).map(renderSmallCell).join("")}</div>
            </div>
          </div>
        </div>
      `;
    })
    .join("");
}

window.toggleDrawer = function (matchId) {
  if (state.openDrawers.has(matchId)) state.openDrawers.delete(matchId);
  else state.openDrawers.add(matchId);
  renderCalculatorMatches();
};

// ============================================================
// SLIP EVALUATION & TICKET SAVING
// ============================================================
function renderSlip() {
  const legsEl = document.getElementById("slipLegs");
  const passEl = document.getElementById("passTypePills");

  if (!state.slip.length) {
    evaluationId++;
    legsEl.innerHTML = `<div class="empty-hint">手动选择比赛，仅供模拟</div>`;
    passEl.innerHTML = `<span class="muted small">选场后自动显示可用过关方式</span>`;
    document.getElementById("slipWarnings").innerHTML = "";
    document.getElementById("slipMetrics").innerHTML = `
      <div class="metric-row"><span>总注数 / 本金</span><strong>0 注 · ¥0</strong></div>
      <div class="metric-row"><span>单注最低返还 / 组合估算上限</span><strong>¥0 ~ ¥0</strong></div>
      <div class="metric-row"><span>组合命中估计（近似）</span><strong>0.0%</strong></div>
      <div class="metric-row"><span>组合期望 EV</span><strong>0.0%</strong></div>`;
    return;
  }

  legsEl.innerHTML = state.slip
    .map(
      (o, idx) => `
      <div class="slip-leg">
        <div>
          <strong>${esc(o.match_num)}</strong> ${esc(o.home_team)} vs ${esc(o.away_team)}
          <div class="muted">${POOL_NAMES[o.pool]} · <strong class="text-blue">${o.label}</strong> @${o.odds} (率${pct(o.model_prob, 0)})</div>
        </div>
        <button class="btn btn-ghost btn-xs" data-remove="${idx}" aria-label="移除选项">✕</button>
      </div>`
    )
    .join("");

  const nMatches = new Set(state.slip.map((x) => x.match_id)).size;
  const opts = PASS_OPTIONS_BY_COUNT[Math.min(8, nMatches)] || [];
  passEl.innerHTML = opts
    .map((pt) => {
      const active = state.passTypes.includes(pt);
      const label = pt === "1x1" ? "单关(1x1)" : pt.replace("x", "串");
      return `<button class="pill ${active ? "active" : ""}" data-pass="${pt}">${label}</button>`;
    })
    .join("");

  evaluateSlip();
}

window.removeSlipIdx = function (idx) {
  state.slip.splice(idx, 1);
  syncDefaultPassTypes();
  renderCalculatorMatches();

  renderSlip();
};

window.togglePassType = function (pt) {
  if (state.passTypes.includes(pt)) {
    if (state.passTypes.length > 1) state.passTypes = state.passTypes.filter((x) => x !== pt);
  } else {
    state.passTypes.push(pt);
  }
  renderSlip();
};

let evaluationId=0;
async function evaluateSlip() {
  const current=++evaluationId;
  $("slipMetrics").textContent="核对中…";
  if (!state.slip.length) return;
  if (state.passTypes.length === 1 && state.passTypes[0] === "1x1" && state.slip.some(o => !o.single_allowed)) {
    $("slipWarnings").textContent = "此选项不支持单关，当前仅展示方向。";
    $("slipMetrics").textContent = "暂无可用单关试算";
    return;
  }
  try {
    const res = await api("/api/ticket/evaluate", {
      method: "POST",
      body: JSON.stringify({
        selections: state.slip,
        pass_types: state.passTypes,
        multiple: state.multiple,
      }),
    });
    if(current!==evaluationId)return;
    const r = res.result;
    const warnEl = document.getElementById("slipWarnings");
    warnEl.innerHTML = (r.warnings || []).map((w) => `<div>⚠️ ${esc(w)}</div>`).join("");

    if (!r.valid) {
      $("slipMetrics").textContent="暂无有效试算";
      warnEl.innerHTML += `<div class="text-red">❌ ${esc(r.error)}</div>`;
      return;
    }
    const evCls = r.expected_ev >= 0 ? "text-green" : "text-gold";
    document.getElementById("slipMetrics").innerHTML = `
      <div class="metric-row"><span>总注数 / 模拟金额</span><strong>${r.bet_count} 注 × ${r.multiple}倍 · ¥${r.stake}</strong></div>
      <div class="metric-row"><span>单注最低返还 / 组合估算上限</span><strong class="text-gold">¥${r.min_return} ~ ¥${r.max_return}</strong></div>
      <div class="metric-row"><span>至少中一注 / 全空</span><strong class="text-blue">${pct(r.expected_prob)} / ${missPct(r.expected_prob)}</strong></div>
      <div class="metric-row"><span>组合数学期望 EV</span><strong class="${evCls}">${r.expected_ev >= 0 ? "+" : ""}${(r.expected_ev * 100).toFixed(1)}% (期望回报 ¥${r.expected_return})</strong></div>
    `;
  } catch (e) {
    if(current===evaluationId){$("slipMetrics").textContent=e.message;toast(e.message);}
  }
}

let savingTicket = false;
let lastSavedSig = "";
let lastSavedAt = 0;

async function saveCurrentSlipTicket() {
  if (savingTicket) return;
  if (!state.slip.length) {
    toast("请先选择至少 1 场比赛的模拟项");
    return;
  }
  const sig = JSON.stringify({
    pt: [...state.passTypes].sort(),
    m: state.multiple,
    legs: state.slip.map((x) => `${x.match_id}:${x.pool}:${x.code}`).sort(),
  });
  if (sig === lastSavedSig && Date.now() - lastSavedAt < 15000) {
    toast("该模拟方案刚刚已保存，请勿重复点击");
    return;
  }
  const btn = document.getElementById("btnSaveTicket");
  const origText = btn ? btn.textContent : "写入模拟账本 · 追踪开奖";
  savingTicket = true;
  if (btn) {
    btn.disabled = true;
    btn.textContent = "⏳ 正在写入账本…";
  }
  const title = document.getElementById("slipTitle").value.trim() ||
    `混合过关方案 (${state.passTypes.map((x) => x.replace("x", "串")).join("+")})`;
  try {
    await api("/api/tickets", {
      method: "POST",
      body: JSON.stringify({
        title,
        tier: "custom",
        pass_types: state.passTypes,
        legs: state.slip,
        multiple: state.multiple,
      }),
    });
    lastSavedSig = sig;
    lastSavedAt = Date.now();
    toast("已写入模拟账本！可在「模拟账本」中追踪开奖结算。");
    document.getElementById("slipTitle").value = "";
    loadLedger();
  } catch (e) {
    toast(`提交失败: ${e.message}`);
  } finally {
    savingTicket = false;
    if (btn) {
      btn.disabled = false;
      btn.textContent = origText;
    }
  }
}

async function deleteSimTicket(tid) {
  try {
    await api(`/api/tickets/${tid}`, { method: "DELETE" });
    toast(`已删除模拟单 #${tid}`);
    loadLedger();
  } catch (e) {
    toast(`删除失败: ${e.message}`);
  }
}

// ============================================================
// MATCH DEEP-DIVE MODAL (FORMULA + INTEL + EXTERNAL ODDS + MANUAL)
// ============================================================
async function loadLedger() {
  try {
    const data = await api("/api/tickets");
    const s = data.summary;
    const profCls = s.total_profit >= 0 ? "text-green" : "text-red";
    document.getElementById("ledgerKpis").innerHTML = `
      <div class="kpi-card">
        <div class="kpi-label">模拟方案总数</div>
        <div class="kpi-val">${s.total_count} 单</div>
        <div class="kpi-sub">待开奖 ${s.pending_count} 单 · 已结算 ${s.settled_count} 单</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">有返还的模拟单</div>
        <div class="kpi-val text-blue">${s.win_rate}%</div>
        <div class="kpi-sub">有返还 ${s.wins} 单 · 盈利 ${s.profitable} 单</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">累计净盈亏</div>
        <div class="kpi-val ${profCls}">${s.total_profit >= 0 ? "+" : ""}¥${s.total_profit}</div>
        <div class="kpi-sub">已结算投入 ¥${s.settled_stake} · 派奖 ¥${s.total_return}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">已结算收益率 (ROI)</div>
        <div class="kpi-val ${profCls}">${s.roi >= 0 ? "+" : ""}${s.roi}%</div>
        <div class="kpi-sub">含待开奖总投入 ¥${s.total_stake}</div>
      </div>
    `;

    document.getElementById("ledgerCurveHint").textContent =
      s.curve.length ? `共 ${s.curve.length} 笔已结算记录` : "暂无已结算记录";
    renderLineChart("ledgerChart", [{ name: "模拟账本盈亏", color: "#10b981", points: s.curve }]);

    const listEl = document.getElementById("ticketsList");
    if (!data.tickets.length) {
      listEl.innerHTML = `<div class="loading-box">暂无手工模拟记录</div>`;
      return;
    }

    listEl.innerHTML = data.tickets
      .map((t) => {
        const stTxt = t.status === "PENDING" ? "待开奖" : t.profit > 0 ? "盈利" : t.profit === 0 ? "持平" : t.actual_return > 0 ? "部分返还，净亏" : "未返还";
        return `
          <div class="ticket-card">
            <div class="row-between" style="flex-wrap:wrap;">
              <div>
                <strong>#${t.id} ${esc(t.title)}</strong>
                <span class="status-badge status-${t.status}" style="margin-left:8px;">${stTxt}</span>
                <div class="muted small" style="margin-top:3px;">
                  提交于 ${t.created_at} · 过关 ${esc(t.pass_types.join(","))} · ${t.bet_count}注×${t.multiple}倍 · 本金 ¥${t.stake}
                  · 理论奖金 ¥${t.min_return}~${t.max_return}
                  ${t.status !== "PENDING" ? ` · <strong class="${t.profit >= 0 ? "text-green" : "text-red"}">实得 ¥${t.actual_return} (${t.profit >= 0 ? "+" : ""}¥${t.profit})</strong>` : ""}
                </div>
              </div>
              <button class="btn btn-ghost btn-xs private" data-del-ticket="${t.id}" title="删除该模拟单">删除</button>
            </div>
            <div class="ticket-legs-wrap">
              ${(t.legs || [])
                .map((lg) => {
                  const hitCls = lg.won === true ? "hit" : lg.won === false ? "miss" : "";
                  const scoreTxt = lg.actual_ft ? ` [实况 ${esc(lg.actual_ft)}]` : "";
                  return `<span class="ticket-leg-chip ${hitCls}">${esc(lg.match_num)} ${esc(lg.home_team)}vs${esc(lg.away_team)} · [${POOL_NAMES[lg.pool]}] ${esc(lg.label)} @${esc(lg.odds)}${scoreTxt}</span>`;
                })
                .join("")}
            </div>
          </div>`;
      })
      .join("");
  } catch (e) {
    toast(`账本加载失败: ${e.message}`);
  }
}

async function settleTickets() {
  const btn = document.getElementById("btnSettleTickets");
  btn.disabled = true;
  btn.textContent = "⏳ 正在核对官方赛果...";
  try {
    const res = await api("/api/tickets/settle", { method: "POST" });
    toast(res.message || "开奖结算完成");
    loadLedger();
  } catch (e) {
    toast(`开奖结算失败: ${e.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = "✅ 一键同步官方开奖结算";
  }
}

// ============================================================
// TAB 4: HISTORICAL BACKTEST LAB
// ============================================================
function populateSettingsForm(cfg) {
  if (!cfg) return;
  [
    "w_market", "w_same_odds", "w_strength_5y", "w_poisson", "w_form", "w_odds_move", "w_intel",
    "dc_rho", "home_advantage", "ht_goal_share",
  ].forEach((k) => {
    const el = document.getElementById(`cfg_${k}`);
    if (el && cfg[k] !== undefined) {
      el.value = cfg[k];
      document.getElementById(`val_${k}`).textContent = Number(cfg[k]).toFixed(2);
    }
  });
}

async function saveConfig() {
  const payload = {
    w_market: Number(document.getElementById("cfg_w_market").value),
    w_same_odds: Number(document.getElementById("cfg_w_same_odds").value),
    w_strength_5y: Number(document.getElementById("cfg_w_strength_5y").value),
    w_poisson: Number(document.getElementById("cfg_w_poisson").value),
    w_form: Number(document.getElementById("cfg_w_form").value),
    w_odds_move: Number(document.getElementById("cfg_w_odds_move").value),
    w_intel: Number(document.getElementById("cfg_w_intel").value),
    dc_rho: Number(document.getElementById("cfg_dc_rho").value),
    home_advantage: Number(document.getElementById("cfg_home_advantage").value),
    ht_goal_share: Number(document.getElementById("cfg_ht_goal_share").value),
  };
  await api("/api/config", { method: "POST", body: JSON.stringify(payload) });
  toast("多源权重已保存，正在重算融合推荐概率！");
  loadDashboard(false);
}

async function resetConfig() {
  const defaults = {
    w_market: 0.45, w_same_odds: 0.08, w_strength_5y: 0.08,
    w_poisson: 0.25, w_form: 0.14, w_odds_move: 0.08, w_intel: 0.08,
    dc_rho: -0.08, home_advantage: 1.12, ht_goal_share: 0.44,
  };
  await api("/api/config", { method: "POST", body: JSON.stringify(defaults) });
  toast("已恢复五年滚动寻优默认权重！");
  loadDashboard(false);
}

// ============================================================
// LIGHTWEIGHT PURE-SVG MULTI-SERIES LINE CHART
// ============================================================
function renderLineChart(containerId, seriesList) {
  const box = document.getElementById(containerId);
  const valid = seriesList.filter((s) => s.points && s.points.length >= 2);
  if (!valid.length) {
    box.innerHTML = `<div class="muted small">暂无足够数据绘制收益曲线</div>`;
    return;
  }

  const W = 680, H = 220, padL = 52, padR = 16, padT = 18, padB = 34;
  const allVals = valid.flatMap((s) => s.points.map((p) => p.profit)).concat([0]);
  const minV = Math.min(...allVals);
  const maxV = Math.max(...allVals);
  const span = Math.max(10, maxV - minV);
  const yOf = (v) => padT + ((maxV - v) / span) * (H - padT - padB);
  const zeroY = yOf(0);

  const paths = valid
    .map((s) => {
      const n = s.points.length;
      const pts = s.points
        .map((p, i) => {
          const x = padL + (i / Math.max(1, n - 1)) * (W - padL - padR);
          const y = yOf(p.profit);
          return `${x.toFixed(1)},${y.toFixed(1)}`;
        })
        .join(" ");
      return `<polyline fill="none" stroke="${s.color}" stroke-width="2.2" points="${pts}" />`;
    })
    .join("");

  const legend = valid
    .map(
      (s) =>
        `<span style="display:inline-flex;align-items:center;gap:5px;font-size:11px;margin-right:12px;"><span style="width:10px;height:3px;background:${s.color};display:inline-block;"></span>${s.name}</span>`
    )
    .join("");

  box.innerHTML = `
    <div style="width:100%;">
      <div style="margin-bottom:6px;display:flex;flex-wrap:wrap;">${legend}</div>
      <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;background:rgba(11,16,27,0.45);border-radius:8px;">
        <line x1="${padL}" y1="${zeroY.toFixed(1)}" x2="${W - padR}" y2="${zeroY.toFixed(1)}" stroke="#475569" stroke-dasharray="4 4" />
        <text x="6" y="${padT + 8}" fill="#8ea0c0" font-size="10">¥${maxV.toFixed(0)}</text>
        <text x="6" y="${zeroY + 4}" fill="#cbd5e1" font-size="10">¥0</text>
        <text x="6" y="${H - padB}" fill="#8ea0c0" font-size="10">¥${minV.toFixed(0)}</text>
        ${paths}
      </svg>
    </div>
  `;
}
document.addEventListener('click',e=>{
 const b=e.target.closest('button');
 if(!b)return;
 const d=b.dataset;
 if(d.option) toggleOption(JSON.parse(d.option));
 if(d.drawer) toggleDrawer(Number(d.drawer));
 if(d.info) showFixture(Number(d.info));
 if(d.remove!==undefined) removeSlipIdx(Number(d.remove));
 if(d.pass) togglePassType(d.pass);
 if(d.delTicket) deleteSimTicket(Number(d.delTicket));
});
