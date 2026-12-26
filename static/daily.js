const outcomes = ["主胜","平局","客胜"];
let dailyTimer, dailyReady = false;
function startDaily(data){
  const d=data.decision;
  $("futureStats").innerHTML=d?dailyStats(d):"暂时无法读取每日对照";
  $("day").onchange=()=>{ $("find").value=""; renderDaily(true); };
  if(!$("day").value && data.meta.dates.length)$("day").value=data.meta.dates[0];
  const cur=state.matchesMap[selected];
  const keep=dailyReady && cur && (!$("day").value || cur.business_date===$("day").value);
  dailyReady=true;
  renderDaily(!keep);
  if(keep)fixtures();
}

function updateDailyStats(stats){
  if(!stats || !state.dashboard?.decision)return;
  state.dashboard.decision.stats=stats;
  $("futureStats").innerHTML=dailyStats(state.dashboard.decision);
}

function dailyStats({stats:s,evaluation:e,fusion_spec:fs,archive_5y:ar}){
  const line=(name,r)=>[name,r.made+" / "+s.days,r.made-r.n,r.n?r.hits+" / "+r.n:"待核",r.n?r.market+" / "+r.n:"待核",r.n?r.same:"待核"];
  const history=e?table(["销售日 11 点","出判断天数","命中","同日市场命中","选场和方向相同","命中率 95% 区间"],
    ["dev","valid"].flatMap(k=>["main","shadow"].map(key=>{
      const r=e[k][key];
      return [(k==="dev"?"开发":"验证")+" · "+(key==="main"?"主判断":"进球模型复核"),(r.n+r.pending)+" / "+e[k].days,r.hits+" / "+r.n,r.market+" / "+r.n,r.same,r.interval?.map(v=>pct(v)).join(" – ")||"—"];
    }))):"未取得历史对照";
  let fusionBlock="";
  if(fs?.evaluations){
    const bw=fs.allocation?.base_weights||{};
    const ev=fs.evaluations;
    const sets=[
      ["滚动寻优集 (2025.01–2026.10)",ev.macro_train_2025_202610],
      ["近期样本外 (2026.11.23–12.24)",ev.macro_oos_20261123_20261224],
      ["开发集 11点回放",ev.study_dev_11],
      ["验证集 11点样本外",ev.study_valid_11_oos],
      ["封存集 11点只读对照",ev.study_test_11_audit],
    ].filter(x=>x[1]);
    const fRows=sets.map(([lbl,v])=>[
      lbl,v.n,
      fmt(v.market?.brier)+" / "+fmt(v.market?.logloss),
      fmt(v.fusion_5y?.brier)+" / "+fmt(v.fusion_5y?.logloss),
      (v.fusion_5y?.delta_brier_vs_market<=0?"":"+")+(v.fusion_5y?.delta_brier_vs_market||0).toFixed(5),
      fmt(v.market?.ece)+" → "+fmt(v.fusion_5y?.ece)
    ]);
    fusionBlock=`<h3>五年多源动态权重寻优与样本外对照</h3>
      <p class="muted">后台五年库：${ar?.completed_with_had||0} 场完赛含胜平负（${esc(ar?.min_date||"—")} 至 ${esc(ar?.max_date||"—")}，${ar?.leagues||0} 个联赛）。滚动寻优基础容量权重：市场锚定 ${pct(bw.w_market||0.8,0)} · 五年同赔 ${pct(bw.w_same_odds||0.08,0)}（有效样本收缩 κ=${fs.allocation?.shrink_kappa||120}） · 五年战力 ${pct(bw.w_strength_5y||0.08,0)} · 盘口多池 ${pct(bw.w_aux_surface||0.04,0)}（温度 T=${fs.allocation?.temp||1.04}）。样本不足时权重自动回流市场基准。</p>
      ${table(["评估分段（严格按赛前日期隔离）","场次","市场 Brier / LogLoss","五年融合 Brier / LogLoss","Brier 改进","校准误差 ECE 变化"],fRows)}`;
  }
  return `<div class="eyebrow">DAILY 04　/　五年多源融合 · 胜平负</div><h2>首次判断跟踪</h2>
    <p class="muted">按首次在线查看的销售日记录，之后改判不会替换原判。只比较双方都已取得有效赛果的日期。未作判断的日子仍计入总天数。</p>
    ${table(["规则","出判断天数","待核对","命中","同日市场命中","完全相同"],[line("五年融合主判断",s.main),line("历史战力同向复核",s.shadow)])}
    ${fusionBlock}
    <h3>旧版历史试算 · 不计入首次判断</h3>${history}
    <p class="muted">每天最多一场，市场也只取当天可用场次里概率最高的一项。历史战力复核在实时模式优先采用五年因果战力模型同向校验。价格保本线单列，不给仓位建议。</p>`;
}

const POOL_SHORT = {HAD:"胜平负",HHAD:"让球",TTG:"总进球",HAFU:"半全场",CRS:"比分"};
function renderWeekendCombos(dash){
  const box=$("weekendCombos");
  if(!box)return;
  const combos=dash?.decision?.weekend_combos||[];
  if(!combos.length || dash.meta.status==="离线" || dash.meta.reason){
    box.hidden=true;
    box.innerHTML="";
    return;
  }
  const icons={anchor_2x1:"🛡️",value_2x1:"⚖️",upside_3x1:"🎯"};
  box.hidden=false;
  box.innerHTML=`
    <div class="combo-head">
      <div>
        <h2>🏆 本期竞彩模拟组合参考 <span class="combo-pill">m.sporttery.cn 对标</span></h2>
        <p class="muted small">五年同赔与赛前基本面 · 各场按独立事件估算，点击场次查看依据。</p>
      </div>
      <div class="combo-disclaimer">⚠️ 绿茵场常有红牌与绝杀冷门，且串关存在叠加抽水，<strong>不存在100%稳赚或必中方案</strong>，仅供模拟对照。</div>
    </div>
    <div class="combo-grid">
      ${combos.map((c,idx)=>`
        <article class="combo-card combo-${esc(c.key)}">
          <div class="combo-top">
            <span class="combo-tag">${icons[c.key]||"⚽"} ${esc(c.tag)}</span>
            <span class="combo-odds">${c.legs.length}串1 · <strong>${Number(c.combined_odds).toFixed(2)}倍</strong> <small>(2元模拟返 ¥${Number(c.return_2yuan).toFixed(2)})</small></span>
          </div>
          <h3>${esc(c.title)}</h3>
          <p class="muted small">${esc(c.subtitle)}</p>
          <div class="combo-legs">
            ${c.leg_summaries.map(lg=>`
              <div class="combo-leg" data-focus="${lg.match_id}" title="点击查看该场五维球探详情">
                <div class="combo-leg-team">
                  <small>${esc(lg.match_num)} · ${esc(lg.league)} · ${esc(lg.kickoff)} · 有效样本 ${Math.round(lg.n_eff||0)}${lg.trap==="HIGH"?" · 高危":""}</small>
                  <strong>${esc(lg.home_team)}${lg.home_rank?`<em class="rk">[${lg.home_rank}]</em>`:""} vs ${esc(lg.away_team)}${lg.away_rank?`<em class="rk">[${lg.away_rank}]</em>`:""}</strong>
                </div>
                <div class="combo-leg-pick">
                  <span>${esc(POOL_SHORT[lg.pool]||lg.pool)} · ${esc(lg.label)}</span>
                  <strong>@${Number(lg.odds).toFixed(2)} <small>(率${pct(lg.prob,0)})</small></strong>
                </div>
              </div>
            `).join("")}
          </div>
          <div class="combo-meter-box">
            <div class="row-between small">
              <span class="hit-lbl">全中概率 <strong>${pct(c.hit_prob,1)}</strong></span>
              <span class="miss-lbl">未中风险 <strong>${pct(c.miss_prob,1)}</strong></span>
            </div>
            <div class="combo-meter">
              <span class="meter-hit" style="width:${(c.hit_prob*100).toFixed(1)}%"></span>
              <span class="meter-miss" style="width:${(c.miss_prob*100).toFixed(1)}%"></span>
            </div>
            <div class="row-between small muted">
              <span>数学期望 EV: <strong class="${c.expected_ev>=0?"text-green":"text-gold"}">${c.expected_ev>=0?"+":""}${(c.expected_ev*100).toFixed(1)}%</strong></span>
              <span>点击场次可看基本面</span>
            </div>
          </div>
          ${c.cover?`<div class="cover-compare">3串1 · 模拟 2 元 1 倍或 6 元 3 倍，概率相同<br>3串4 · 8 元含三组 2串1 和一组 3串1<br>至少中一注 ${pct(c.cover.expected_prob)} · 全空 ${pct(1-c.cover.expected_prob)} · EV ${pct(c.cover.expected_ev)}<button class="btn btn-ghost btn-sm" data-load-combo="${idx}" data-cover="1">模拟 3串4</button></div>`:""}
          <p class="combo-risk">${esc(c.risk_warning)}</p>
          <button type="button" class="btn btn-pitch btn-sm btn-block" data-load-combo="${idx}">载入模拟选单 · ${c.legs.length}串1 →</button>
        </article>
      `).join("")}
    </div>`;
}

function renderDaily(focus=false){
  clearTimeout(dailyTimer);
  const dash=state.dashboard;
  if(!dash)return;
  renderWeekendCombos(dash);
  const day=$("day").value, board=$("daily"), group=dash.decision?.days[day];
  if(focus){
    selected=group?.pick?.id||null;
    fixtures();
  }
  if(dash.meta.status==="离线" || dash.meta.reason){
    const hasRows=dash.matches.length>0;
    board.textContent=dash.meta.status==="离线"?(hasRows?"仅可查看上次赛程，已暂停判断和模拟。":"尚未取得有效赛程，暂不判断。"):dash.meta.reason;
    return;
  }
  if(!group){
    board.textContent=!dash.decision?"无法核对判断记录，暂停筛选。":day||!dash.matches.length?"暂无可用场次，不作判断。":"请选择一个销售日查看主判断。";
    return;
  }
  const {pick:x,skipped,total,qualified,first}=group;
  const valid=dash.decision.evaluation?.valid.main;
  const ar5=dash.decision?.archive_5y;
  const remaining=Date.parse(group.expires)-Date.now();
  if(x && !(remaining>0)){
    board.textContent="判断已过期。请刷新赛程，核对在售状态和最新赔率。";
    return;
  }
  let main="";
  if(x){
    dailyTimer=setTimeout(()=>renderDaily(),remaining+30);
    const m=state.matchesMap[x.id], r=m.review, f=m.fusion, team=[m.home_team+" 胜","双方战平",m.away_team+" 胜"][x.index];
    const checkName=x.check_source==="strength_5y"?"五年战力":"进球模型";
    const check=x.check==null?checkName+"未覆盖":x.corroborated?checkName+"同向":x.check===x.index?checkName+"并列无唯一方向":checkName+"不同意，偏向"+outcomes[x.check];
    const diff=(x.need-x.p)*100;
    const price=x.need==null?"价格缺失":diff>0?"低于保本线 "+diff.toFixed(1)+" 个百分点":"达到理论保本线，优势待验证";
    const ew=f?.weights_effective;
    const so=f?.same_odds_detail;
    const cohAll=so?.cohorts?.all;
    const cohStr=so?.cohorts?.structure;
    const weightTxt=ew?`动态权重：市场 ${pct(ew.market,0)} · 同赔 ${pct(ew.same_odds,0)} · 战力 ${pct(ew.strength_5y,0)} · 多池 ${pct(ew.aux_surface,0)}`:"";
    const sameTxt=(so?.available && cohAll?.n)?`五年同赔 ${cohAll.n} 场${cohStr?.n?`（同让球单关 ${cohStr.n} 场）`:""}：${outcomes[x.index]}打出 ${pct(cohAll.rates[x.index])}${cohAll.ci95?.[x.index]?` [${cohAll.ci95[x.index].map(v=>pct(v,0)).join("–")}]`:""}`:"五年同赔样本不足，已收缩回市场基准";
    const rkTxt=(m.home_rank||m.away_rank)?`（排名 #${m.home_rank||"—"} vs #${m.away_rank||"—"}）`:"";
    const inj=m.fundamentals?.injuries||{};
    const formTxt=inj.headline||"伤停未核实";
    main=`<div class="daily-grid">
      <div><div class="eyebrow">${esc(m.match_num)}　/　${esc(m.league)}　/　${esc(ts(r.scheduled).slice(5,16))} 开赛</div>
      ${m.trap?.level==="HIGH"?`<p class="trap-high">高危暗雷 · ${esc(m.trap.reasons.map(a=>a.reason).join("，"))}</p>`:""}
      <h2>${esc(team)} <span>${pct(x.p)}</span></h2>
      <p>${esc(m.home_team)} vs ${esc(m.away_team)}${esc(rkTxt)}　·　五年融合 ${outcomes[x.index]}</p>
      ${formTxt?`<p class="muted small">${esc(formTxt)}</p>`:""}
      <button class="daily-link" data-focus="${x.id}">查看五维基本面、同赔与权重依据 ↓</button></div>
      <div><b>多源融合与同赔实证</b><p>${esc(sameTxt)}</p>
      <p class="muted">${esc(weightTxt)}</p>
      <p class="muted">市场去水 ${pct(x.base)} · ${esc(check)}</p></div>
      <div><b>可能错在哪</b><p>其余结果合计 ${pct(1-x.p)}，次高为${outcomes[x.alt]} ${pct(x.runner)}（领先 ${((x.p-x.runner)*100).toFixed(1)} 个百分点）。</p>
      <p class="muted">${r.confirmed.length?"已有交叉证据，影响未验证":"阵容等事实缺少交叉核实"}。官方伤停微调尚待前瞻验证。</p></div>
      <div><b>价格判断</b><p class="price-gap">${price}</p><p>理论 EV ${x.odds?pct(x.p*x.odds-1):"未知"} · 有效样本 ${Math.round(so?.n_eff||0)}</p><p class="muted">${x.need?"赔率 "+x.odds.toFixed(2)+" · 保本需 "+pct(x.need):"无法试算"}${m.pool_flags.HAD.single?" · 支持单关":" · 非单关"}</p></div>
    </div>`;
  }else{
    const counts=new Map();
    skipped.forEach(v=>counts.set(v.reason,(counts.get(v.reason)||0)+1));
    main=`<h2>本日暂不判断</h2><p>${[...counts].map(([r,n])=>esc(r)+" "+n+" 场").join("　·　")}</p>`;
  }
  const locked=first?.changed?"首次记录为"+(first.call?esc(first.name.join(" "))+" "+outcomes[first.call[1]]:"暂不判断")+"，本次有变化":first?"与首次记录一致":"未留档";
  const dbBadge=ar5?.completed_with_had?` · 五年库 ${ar5.completed_with_had} 场`:"";
  const risks=dash.matches.filter(m=>m.business_date===day && ["MEDIUM","HIGH"].includes(m.trap?.level))
    .sort((a,b)=>b.trap.trap_score-a.trap.trap_score).slice(0,3);
  const strip=risks.length?`<aside class="trap-strip"><strong>💣 今日大热排雷榜</strong>${risks.map(m=>
    `<button data-focus="${m.match_id}"><b class="${m.trap.level==="HIGH"?"trap-high":"trap-mid"}">${m.trap.level==="HIGH"?"高危":"注意"} ${m.trap.trap_score} 分</b> ${esc(m.match_num)} · ${esc(m.trap.team)} @${m.trap.odds}<small>${esc(m.trap.reasons.slice(0,2).map(a=>a.reason).join(" · "))}${m.trap.reasons.length>2?" 等 "+m.trap.reasons.length+" 项":""}</small></button>`).join("")}</aside>`:"";
  board.innerHTML=`<div class="daily-title"><strong>${total} 场中 ${qualified} 场达标　·　${x?"聚焦 1 场":"暂不选场"}${esc(dbBadge)}</strong><span>${locked}${first?" · "+esc(ts(first.at).slice(5,16)):""}</span></div>
    ${strip}${main}
    <div class="daily-bottom"><details><summary>其余 ${skipped.length} 场及五年融合筛选规则</summary>
    <p>只比较本销售日可用胜平负。先排除过期、停售、证据冲突和赔率超过 24 小时未更新的场次。采用五年多源融合概率（市场去水 + 五年体彩同赔核密度收缩 + 五年因果战力 Elo/泊松 + 盘口多池动量）：要求首位至少 55%、领先次位至少 15 个百分点，且与市场方向一致。</p>
    <p>五年历史库严格按赛前日期截断，样本稀缺时权重自动退回市场锚定，避免小样本“100%”误导。价格保本线单列，不提供下单或仓位建议。</p>
    ${skipped.map(y=>{const m=state.matchesMap[y.id];return `<button class="skip" data-focus="${y.id}"><span>${esc(m?m.match_num+"　"+m.home_team+" vs "+m.away_team:"ID "+y.id)}</span><span>${esc(y.reason)}</span></button>`}).join("")}</details>
    <button class="daily-link" id="seeTrack">${valid?`旧版验证集命中 ${valid.hits}/${valid.n} · 同日市场 ${valid.market}/${valid.n} · `:""}查看权重与跟踪 →</button></div>`;
}
$("daily").onclick=e=>{
  if(e.target.closest("#seeTrack")){document.querySelector('[data-tab="backtest"]').click();$("futureStats").scrollIntoView();return}
  const btn=e.target.closest("[data-focus]");
  if(!btn)return;
  selected=Number(btn.dataset.focus);
  $("find").value="";
  fixtures();
  $("detail").focus({preventScroll:true});
  $("detail").scrollIntoView();
};
if($("weekendCombos")){
  $("weekendCombos").onclick=e=>{
    const loadBtn=e.target.closest("[data-load-combo]");
    if(loadBtn){
      const idx=Number(loadBtn.dataset.loadCombo);
      const c=state.dashboard?.decision?.weekend_combos?.[idx];
      if(!c)return;
      state.slip=c.legs.map(x=>({...x}));
      state.passTypes=loadBtn.dataset.cover?["3x4"]:[...c.pass_types];
      state.multiple=1;
      const multEl=$("slipMultiple"); if(multEl)multEl.value="1";
      const titleEl=$("slipTitle"); if(titleEl)titleEl.value=c.tag+" "+state.passTypes[0].replace("x","串");
      document.querySelector('[data-tab="calculator"]').click();
      renderCalculatorMatches();
      renderSlip();
      const slipCard=document.querySelector(".slip-card");
      if(slipCard && innerWidth<1120)slipCard.scrollIntoView({behavior:"smooth"});
      toast("⚽ 已载入「"+c.title+"」到模拟选单！");
      return;
    }
    const focusEl=e.target.closest("[data-focus]");
    if(focusEl){
      const mid=Number(focusEl.dataset.focus);
      const m=state.matchesMap[mid];
      if(m && $("day").value && $("day").value!==m.business_date){
        $("day").value=m.business_date;
        renderDaily(false);
      }
      selected=mid;
      $("find").value="";
      fixtures();
      $("detail").scrollIntoView({behavior:"smooth"});
    }
  };
}
$("detail").tabIndex=-1;
new MutationObserver(()=>{
  const notice=$("detail").querySelector(".warn");
  if(notice && notice.textContent.startsWith("不作判断"))notice.prepend("情报调整　");
}).observe($("detail"),{childList:true});
document.addEventListener("visibilitychange",()=>{if(!document.hidden && state.dashboard)renderDaily()});

