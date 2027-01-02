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


let dailyTimer;
const outcomes = ["主胜","平局","客胜"];
const price = odds => Number.isFinite(odds) && odds>1 ? "@"+odds.toFixed(2) : "暂无赔率";
const netReturn = ev => Number.isFinite(ev) ? (ev>=0?"+":"")+pct(ev) : "待核实";
const matchup = m => esc(m.home_team)+" vs "+esc(m.away_team);
const evidenceLink = m => `<button class="daily-link" data-focus="${m.match_id}">后台依据 ↗</button>`;
const matchInfo = m => `${esc(m.match_num)} · ${esc(m.league)} ${esc(m.match_date.slice(5))} ${esc(m.match_time.slice(0,5))}${(m.pool_flags.HAD?.single||m.pool_flags.HHAD?.single)?' <span class="single-badge">单关</span>':""}`;
const stancePill = m => m?.verdict ? `<span class="stance-pill stance-${esc(m.verdict.tone||'skip')}">${esc(m.verdict.badge)}</span>` : "";

function injuryHint(m){
  const inj=m.fundamentals?.injuries;
  return [["主",inj?.home_summary],["客",inj?.away_summary]].map(([side,s])=>{
    const count=s?.core?.length;
    if(!count && !s?.key_gk_out)return "";
    return side+(count?"缺"+count+"主力":"")+(s.key_gk_out?" 🧤一门缺阵":"");
  }).filter(Boolean).join(" · ");
}
function highlight(m,index){
  const points=[injuryHint(m)];
  if(m.home_rank && m.away_rank)points.push(`排名 主${esc(m.home_rank)} / 客${esc(m.away_rank)}`);
  const ext=m.external||{};
  if(Number.isInteger(index) && ext.ext_odds?.p_ext_had?.[index]){
    points.push(`外盘参考 ${pct(ext.ext_odds.p_ext_had[index],0)}`);
  }
  if(ext.fatigue?.summary)points.push(esc(ext.fatigue.summary));
  if(ext.weather?.available && ["MODERATE","SEVERE"].includes(ext.weather.severity))points.push(esc(ext.weather.label));
  if(ext.lineup?.confirmed)points.push("临场首发已出");
  const all=m.fusion?.same_odds_detail?.cohorts?.all;
  if(all?.n>=25 && Number.isFinite(all.rates?.[index])){
    points.push(`体彩历史同赔 ${all.n} 场，${outcomes[index]}占 ${pct(all.rates[index],0)}`);
  }
  return points.filter(Boolean).join(" · ") || "阵容信息不足，留意临场变化";
}

// 接口按回报排序。复制后只按概率展示，保留计算器中的原始顺序。
function ranked(m,pool){
  if(m?.pool_flags?.[pool]?.status!=="Selling")return [];
  return (m.analysis.pools[pool]||[]).filter(o=>Number.isFinite(o.model_prob) && o.odds>1)
    .sort((a,b)=>b.model_prob-a.model_prob);
}
function singleOption(group){
  const x=group?.pick;
  if(!x || !(Date.parse(group.expires)>Date.now()))return;
  return ranked(state.matchesMap[x.id],"HAD").find(o=>o.code==="HDA"[x.index]);
}
function ttgPicksBlock(items){
  if(!items || !items.length)return "";
  const cards=items.map(it=>{
    const opts=it.legs.map(o=>`${esc(o.label)} ${price(o.odds)}`).join(" + ");
    const chips=(it.intel_tags||[]).map(t=>`<span class="intel-chip">${esc(t)}</span>`).join("");
    return `<div class="ttg-hero-item">
      <div><small>王牌总进球双选 · ${esc(it.match_num)} ${esc(it.league)} ${esc(it.kickoff)}${it.single_allowed?' <span class="single-badge">单关</span>':""} <span class="stance-pill stance-good">${esc(it.rhythm)}</span></small>
        <h3>${esc(it.home_team)} vs ${esc(it.away_team)} · <span>${opts}</span></h3>
        ${chips?`<div class="intel-chips">${chips}</div>`:""}
      </div>
      <div><b>两档合中 ${pct(it.top2_prob)} · 落空 ${missPct(it.top2_prob)}</b>
        <div class="pick-meter" aria-hidden="true"><span style="width:${pct(it.top2_prob)}"></span></div>
        <small>期望 ${it.exp_goals.toFixed(2)} 球 · 双选均摊抽水回报 ${netReturn(it.avg_ev)}</small></div>
      <div class="pick-actions"><button class="btn btn-pitch btn-sm" data-ttg-pick="${it.match_id}">${it.single_allowed?"带入单关双选 →":"带入选单 →"}</button>
        <button class="daily-link" data-focus="${it.match_id}">后台依据 ↗</button></div>
    </div>`;
  }).join("");
  return `<div class="ttg-hero-wrap"><div class="ttg-hero-head"><strong>🎯 今日最稳总进球双选</strong><small>体彩盘 + 外盘大小球 + 射门火力 + 天气四维共振</small></div>${cards}</div>`;
}
function singleCard(group, rows=[], ttgItems=[]){
  if(!$("day").value)return "请选择一个销售日查看今日精选。";
  const x=group?.pick;
  let straightHtml="";
  if(!x){
    const fadeCnt=rows.filter(m=>m.verdict?.stance==="FADE_UPSET").length;
    const hotCnt=rows.filter(m=>m.verdict?.stance==="SKIP_OVERHEATED").length;
    const deepCnt=rows.filter(m=>m.verdict?.stance==="HHAD_ONLY").length;
    const parts=[];
    if(fadeCnt)parts.push(`${fadeCnt} 场触发高危已一票否决正路（转入下方反搏受让）`);
    if(hotCnt)parts.push(`${hotCnt} 场低赔虚高无优势建议不买`);
    if(deepCnt)parts.push(`${deepCnt} 场官方仅开让球深盘`);
    const detail=parts.length?`：${parts.join("，")}。胜负正路建议空仓，可优先看上方总进球双选。`:"（今日胜负盘面胶着无正路优势，宁缺毋滥，可优先看上方总进球双选）";
    straightHtml=`<div class="straight-empty">本日单场稳胆暂空${detail}</div>`;
  }else{
    const option=singleOption(group);
    if(!option)straightHtml=`<div class="straight-empty">已过期或赔率不全，请刷新赛程。</div>`;
    else{
      const m=state.matchesMap[x.id];
      const team=[m.home_team,"",m.away_team][x.index];
      straightHtml=`<div class="single-pick">
        <div><small>单场明朗胜负 · ${matchInfo(m)} ${stancePill(m)}</small>
          <h2>${esc(team)} ${outcomes[x.index]} <span>${price(option.odds)}</span></h2>
          <b>${matchup(m)}</b>
        </div>
        <div><b>预计命中率 ${pct(x.p)} · 落空风险 ${missPct(x.p)}</b>
          <div class="pick-meter" aria-hidden="true"><span style="width:${pct(x.p)}"></span></div>
          <p>含体彩抽水预期回报 ${netReturn(x.p*option.odds-1)}</p>
          <small>${highlight(m,x.index)}</small></div>
        <div class="pick-actions"><button class="btn btn-pitch btn-sm" data-single="${x.id}">带入模拟选单 →</button>
          ${evidenceLink(m)}</div>
      </div>`;
    }
  }
  return ttgPicksBlock(ttgItems)+straightHtml;
}

const comboNames={anchor_2x1:"明朗胜负 · 2串1",ttg_2x1:"王牌总进球双选 · 2串1",value_2x1:"让球博弈 2串1",upside_3x1:"小注高倍 3串1 / 3串4"};
function comboReady(c){
  return c?.legs.every(o=>{
    const m=state.matchesMap[o.match_id];
    return m && Date.parse(m.review.scheduled)>Date.now() &&
      m.pool_flags[o.pool]?.all_up && m.pool_flags[o.pool].status==="Selling";
  });
}
function comboCard(c,i){
  if(!comboReady(c))return "";
  const isTtg=c.key==="ttg_2x1";
  const legs=c.leg_summaries.map(l=>{
    const m=state.matchesMap[l.match_id];
    const lineTxt=isTtg?`${POOL_NAMES[l.pool]} · ${esc(l.label)} (合${pct(l.prob,0)})`:`${POOL_NAMES[l.pool]} · ${esc(l.label)} ${price(l.odds)} (率${pct(l.prob,0)})`;
    return `<button class="combo-leg" data-focus="${l.match_id}" title="后台依据 ↗">
      <strong>${esc(l.match_num)} · ${matchup(m)} ↗</strong>
      <span>${lineTxt}</span>
      <small>${m.trap?.level==="HIGH"?"⚠️ 防冷 · ":""}${highlight(m)}</small>
    </button>`;
  }).join("");
  const badgeRight=isTtg?`4注8元 · 返¥${Number(c.min_return||0).toFixed(0)}~${Number(c.max_return||0).toFixed(0)}`:`${c.leg_summaries.length}串1 · ${c.combined_odds.toFixed(2)}倍`;
  const cover=c.cover?`<div class="cover-compare">
    <b>3串4 容错</b> · 8元4注 · 至少中一注 ${pct(c.cover.expected_prob)} · 全空 ${missPct(c.cover.expected_prob)}
    <div class="row-between"><span>含体彩抽水预期回报 ${netReturn(c.cover.expected_ev)}</span>
    <button class="btn btn-ghost btn-sm" data-load-combo="${i}" data-cover="1">模拟 3串4</button></div></div>`:"";
  return `<article class="combo-card combo-${esc(c.key)}">
    <div class="combo-top"><h3>${comboNames[c.key]||esc(c.tag)}</h3><span class="combo-odds">${badgeRight}</span></div>
    <div class="combo-legs">${legs}</div>
    <div class="combo-meter-box">
      <div class="row-between small"><span class="hit-lbl">全中概率 <strong>${pct(c.hit_prob)}</strong></span>
        <span class="miss-lbl">未中风险 <strong>${missPct(c.hit_prob)}</strong></span></div>
      <div class="combo-meter"><span class="meter-hit" style="width:${pct(c.hit_prob)}"></span><span class="meter-miss" style="width:${missPct(c.hit_prob)}"></span></div>
      <small>含体彩抽水预期回报 ${netReturn(c.expected_ev)}</small>
    </div>${cover}
    <button class="btn btn-primary btn-sm" data-load-combo="${i}">带入模拟选单 · ${c.leg_summaries.length}串1 →</button>
  </article>`;
}

function trapReason({reason}){
  if(reason.startsWith("同赔"))return reason.includes("显著")?"五年同赔下热门胜率明显虚高":"相似赔率下热门过去胜率偏低";
  if(reason.startsWith("让平"))return "当心恰好净胜"+(reason.match(/\d+/)?.[0]||"指定")+"球";
  if(reason.includes("门将"))return "主力门将缺阵";
  if(reason.includes("伤停"))return "主力伤停影响比对手大";
  if(reason.startsWith("主队主场"))return "主队近期主场不易输球";
  if(reason.startsWith("主队交锋"))return "主队过往交锋不落下风";
  if(reason.includes("失球"))return "近期失球较多";
  if(reason.includes("Elo"))return "热门方实力优势不明显";
  if(reason.includes("多源融合"))return "模型胜率显著低于盘口预期";
  if(reason.includes("外盘"))return "外盘方向明显看淡热门方";
  if(reason.includes("赛程") || reason.includes("疲劳"))return "热门方赛程密集体能偏累";
  if(reason.includes("射门质量"))return "近期进球明显高于真实射门表现";
  return "风险原因待核实";
}
function alternative(m){
  const anti=m.verdict?.counter;
  if(anti)return `防 ${esc(anti.label)} ${price(anti.odds)}`;
  const handicap=ranked(m,"HHAD");
  const draw=handicap.find(o=>o.code==="D");
  const home=m.trap.fav_side==="H";
  const other=handicap.find(o=>o.code===(home?"A":"H"));
  if((home?m.goal_line<0:m.goal_line>0) && draw?.model_prob>=.24 && other){
    return `防 ${esc(draw.label)} ${price(draw.odds)} 或 ${home?"客受让负":"主受让胜"} ${price(other.odds)}`;
  }
  const tie=ranked(m,"HAD").find(o=>o.code==="D");
  const best=other && (!tie || other.model_prob>tie.model_prob)?other:tie;
  return best?`防 ${esc(best.label)} ${price(best.odds)}`:"暂无可核实的防冷赔率";
}
function trapCards(rows){
  const risks=rows.filter(m=>["HIGH","MEDIUM"].includes(m.trap?.level) && m.verdict?.stance!=="LEAN_STRAIGHT")
    .sort((a,b)=>b.trap.trap_score-a.trap.trap_score).slice(0,4);
  return risks.map(m=>{
    const t=m.trap;
    const isShootout=m.verdict?.stance==="SHOOTOUT_WATCH";
    const isHigh=t.level==="HIGH" && !isShootout;
    const antiBtn=isHigh && m.verdict?.counter?`<button class="btn btn-ghost btn-sm" data-counter="${m.match_id}">反搏受让 →</button>`:"";
    const badge=isShootout?'<b class="stance-pill stance-deep">⚡大球对攻·慎反搏</b>':isHigh?'<b class="trap-high">高危禁买正路</b>':'<b class="trap-mid">虚高建议不买</b>';
    const advice=isShootout?`期望 ${t.exp_goals} 球属敞口大球局，强队易直接穿盘，重点看 3/4/5 球总进球`:isHigh?"已从正路推荐一票否决 · 禁追低赔正路，可反搏受让":"已从正路推荐剔除 · 蚊子肉偏热无优势，建议直接不买";
    const bottomHint=isShootout?`💡 大球局慎反搏受让，参考总进球 3/4/5 球`:`💡 ${alternative(m)}`;
    return `<article class="trap-card card">
      <div>${badge}
      <strong>${esc(m.match_num)} ${matchup(m)}</strong> · 大热方 ${esc(t.team)} ${price(t.odds)}</div>
      <p>${t.reasons.map(trapReason).join(" · ")}（${advice}）</p>
      <div class="row-between"><b>${bottomHint}</b><div>${antiBtn} ${evidenceLink(m)}</div></div>
    </article>`;
  }).join("")||'<div class="sync-ok">✅ 本销售日暂无触发高危或虚高预警的低赔热门场次</div>';
}

function poolValue(m,pool){
  const sorted=ranked(m,pool);
  const first=sorted[0];
  if(!first)return pool==="HAD"?'<span class="muted">未开单胜平负</span>':"暂未开售";
  if(pool==="HAD" || pool==="HHAD"){
    let badge="";
    if(pool==="HAD" && m.trap?.level==="HIGH" && m.trap.fav_side===first.code){
      badge='<b class="trap-high">🚫禁正路·防冷</b>';
    }
    if(pool==="HHAD" && Math.abs(m.goal_line)===1){
      const draw=sorted.find(o=>o.code==="D")?.model_prob;
      const past=m.fusion?.same_odds_detail?.hhad_same_line?.raw_probs?.D;
      if(draw>=.245 || past>=.255){
        badge=`<b class="draw-alert" title="${draw>=.245?"本场让平概率":"历史同线让平率"}">⚡防让平(${pct(draw>=.245?draw:past,0)})</b>`;
      }
    }
    return `<strong>${esc(first.label)} ${price(first.odds)}</strong> <small>(${pct(first.model_prob,0)})</small>${badge}`;
  }
  const top=sorted.slice(0,2);
  if(pool==="TTG"){
    const [a,b]=top.map(o=>Number(o.code.slice(1))).sort((a,b)=>a-b);
    const label=b===a+1?`${a}~${b}${b===7?"+":""}球`:top.map(o=>esc(o.label)).join(" / ");
    return `<strong>${label}</strong> <small>(${top.length===2?"合":""}${pct(top.reduce((n,o)=>n+o.model_prob,0),0)})</small>`;
  }
  if(pool==="CRS"){
    const concrete=o=>/^\d+:\d+$/.test(o.label);
    return sorted.sort((a,b)=>Number(concrete(b))-Number(concrete(a))).slice(0,2)
      .map(o=>`<span>${esc(o.label)} <small>${price(o.odds)}</small></span>`).join(" / ");
  }
  return top.map(o=>esc(o.label)).join(" / ");
}
function salesRows(dash){
  const day=$("day").value;
  return dash.matches.filter(m=>(!day||m.business_date===day) && Date.parse(m.review.scheduled)>Date.now())
    .sort((a,b)=>a.business_date.localeCompare(b.business_date)||a.match_num.localeCompare(b.match_num,"zh",{numeric:true})||
      Date.parse(a.review.scheduled)-Date.parse(b.review.scheduled));
}
function renderPools(rows){
  const query=$("poolSearch").value.trim().toLowerCase();
  const matches=rows.filter(m=>[m.home_team,m.away_team,m.match_num,m.league].join(" ").toLowerCase().includes(query));
  const pools=Object.keys(POOL_NAMES);
  const names={...POOL_NAMES,CRS:"高概率比分"};
  const heading=`<div class="pool-row pool-heading"><span>场次与对阵 · 北京时间</span>${pools.map(k=>`<span>${names[k]}</span>`).join("")}<span>详细资料</span></div>`;
  const body=matches.map(m=>`<article class="pool-row" data-match="${m.match_id}">
    <div class="pool-match"><small>${matchInfo(m)} ${stancePill(m)}</small><strong>${matchup(m)}</strong><span>${injuryHint(m)||esc(m.verdict?.summary||"")}</span></div>
    ${pools.map(k=>`<div data-pool="${k}"><span class="slot-title">${names[k]}</span>${poolValue(m,k)}</div>`).join("")}
    ${evidenceLink(m)}
  </article>`).join("");
  $("allPoolsBoard").innerHTML=body?heading+body:'<p class="empty">没有符合条件的比赛。</p>';
}

function renderRules(d){
  $("skipped").innerHTML=Object.entries(d?.days||{}).map(([day,g])=>{
    const first=g.first;
    const locked=first?.changed?"首次记录为"+(first.call?esc(first.name.join(" "))+" "+outcomes[first.call[1]]:"暂不判断")+"，本次有变化":first?"与首次记录一致":"未留档";
    return `<h3>${esc(day)} · ${g.total} 场中 ${g.qualified} 场达标</h3>
      <p>${locked} ${first?esc(ts(first.at)):""}</p>
      ${g.skipped.map(y=>{
        const m=state.matchesMap[y.id];
        return `<button class="skip" data-focus="${y.id}"><span>${m?esc(m.match_num)+" "+matchup(m):esc(y.id)}</span><span>${esc(y.reason)}</span></button>`;
      }).join("")}`;
  }).join("");
}
function pausePlans(message){
  $("planNotice").hidden=false;
  $("planNotice").textContent=message;
  $("daily").textContent="暂停赛前判断和组合模拟。";
  $("weekendCombos").replaceChildren();
  $("trapBoard").textContent=$("allPoolsBoard").textContent="暂无可核实的赛前数据。";
}
function expiresAt(meta){
  return Date.parse(meta.last_update_time)+(meta.ttl??600)*1000;
}
function smartParlaySection(plans){
  if(!plans || !plans.length)return "";
  const cards=plans.map((p,idx)=>{
    if(!comboReady(p))return "";
    const legLines=p.leg_summaries.map(l=>`<li><span>${esc(l.match_num)} ${esc(l.home_team)} vs ${esc(l.away_team)}</span><b>${esc(l.label)}</b></li>`).join("");
    const retTxt=p.min_return===p.max_return?`返 ¥${Number(p.max_return).toFixed(1)}`:`返 ¥${Number(p.min_return).toFixed(0)}~${Number(p.max_return).toFixed(0)}`;
    const ptLbl=(p.pass_types?.[0]||"").replace("x","串");
    return `<article class="smart-parlay-card">
      <div class="combo-top"><h4>${esc(p.title)}</h4><span class="combo-odds">¥${Number(p.stake).toFixed(0)} · ${retTxt}</span></div>
      <p class="muted small">${esc(p.subtitle)}</p>
      <ul class="smart-legs">${legLines}</ul>
      <div class="row-between small"><span>命中 ${pct(p.hit_prob,2)} · 落空 ${missPct(p.hit_prob)}</span><span>抽水回报 ${netReturn(p.expected_ev)}</span></div>
      <button class="btn btn-ghost btn-sm" data-smart-parlay="${idx}">一键带入 ${esc(ptLbl)} 试算 →</button>
    </article>`;
  }).filter(Boolean).join("");
  if(!cards)return "";
  return `<div class="smart-parlay-wrap"><div class="smart-parlay-head"><h3>🎲 以小博大智能配单（5串1 / 6串1 / 容错保底）</h3><small>自动剔除低性价比超低赔、高危暗雷与一球卡盘 · 严格建议 2~12 元娱乐</small></div><div class="smart-parlay-grid">${cards}</div></div>`;
}

function renderDaily(){
  clearTimeout(dailyTimer);
  const dash=state.dashboard;
  if(!dash)return;
  const {meta,decision}=dash;
  const now=Date.now(), expires=expiresAt(meta);
  if(meta.status==="离线" || meta.reason || !(expires>now)){
    return pausePlans(meta.status==="离线"?"当前离线，请联网后刷新赛程。":!dash.matches.length?"当前没有可用赛程，请稍后刷新。":"数据异常或已过期，请刷新赛程。");
  }
  $("planNotice").hidden=true;
  const group=decision?.days?.[$("day").value];
  const times=[expires,Date.parse(group?.expires),...dash.matches.map(m=>Date.parse(m.review.scheduled))];
  dailyTimer=setTimeout(renderDaily,Math.min(...times.filter(t=>t>now))-now+30);
  const rows=salesRows(dash);
  const ttgItems=decision?.ttg_picks?.[$("day").value]||[];
  $("daily").innerHTML=rows.length && decision?singleCard(group,rows,ttgItems):"暂无可用场次或单场判断。";
  const combos=(decision?.weekend_combos||[]).map(comboCard).join("");
  const smartHtml=smartParlaySection(decision?.smart_parlays||[]);
  $("weekendCombos").innerHTML=(combos?`<p class="muted small">本期组合可跨销售日 · 各场按独立结果估算，命中不代表盈利。点对阵查看依据。</p>
    <div class="combo-grid">${combos}</div>`:'<p class="muted">暂无符合条件的组合。</p>')+smartHtml;
  $("trapBoard").innerHTML=rows.length?trapCards(rows):"暂无在售比赛。";
  renderPools(rows);
}
function startDaily(data){
  const d=data.decision;
  $("futureStats").innerHTML=d?dailyStats(d):"暂时无法读取每日对照";
  renderRules(d);
  renderDaily();
}

function loadPlan(button){
  const dash=state.dashboard;
  if(!dash || dash.meta.reason || dash.meta.status==="离线" || !(expiresAt(dash.meta)>Date.now()))return renderDaily();
  const c=dash.decision?.weekend_combos?.[button.dataset.loadCombo];
  if(button.dataset.smartParlay!==undefined){
    const sp=dash.decision?.smart_parlays?.[button.dataset.smartParlay];
    if(!comboReady(sp))return renderDaily();
    state.slip=sp.legs.map(o=>({...o}));
    state.passTypes=[...sp.pass_types];
    $("slipTitle").value=sp.tag;
  }else if(button.dataset.ttgPick){
    const day=$("day").value;
    const item=(dash.decision?.ttg_picks?.[day]||[]).find(x=>String(x.match_id)===button.dataset.ttgPick);
    if(!item || !item.legs?.length)return renderDaily();
    state.slip=item.legs.map(o=>({...o}));
    state.passTypes=item.single_allowed?["1x1"]:[];
    $("slipTitle").value="总进球双选 "+item.match_num;
  }else if(button.dataset.counter){
    const m=state.matchesMap[button.dataset.counter];
    const o=m?.verdict?.counter;
    if(!o)return renderDaily();
    state.slip=[{...o}];
    state.passTypes=o.single_allowed?["1x1"]:[];
    $("slipTitle").value="反搏受让 "+o.match_num;
  }else if(button.dataset.single){
    const o=singleOption(dash.decision?.days?.[$("day").value]);
    if(!o || String(o.match_id)!==button.dataset.single)return renderDaily();
    state.slip=[{...o}];
    state.passTypes=["1x1"];
    $("slipTitle").value="单场重点 "+o.match_num;
  }else{
    if(!comboReady(c))return renderDaily();
    state.slip=c.legs.map(o=>({...o}));
    state.passTypes=button.dataset.cover?["3x4"]:[...c.pass_types];
    $("slipTitle").value=c.tag+" "+state.passTypes[0].replace("x","串");
  }
  state.multiple=1;
  $("slipMultiple").value="1";
  openTab("calculator");
  renderCalculatorMatches();
  renderSlip();
  document.querySelector(".slip-card").scrollIntoView({block:"nearest"});
}
$("day").onchange=renderDaily;
$("poolSearch").oninput=()=>{
  const dash=state.dashboard;
  if(!$("planNotice").hidden)return;
  if(dash && expiresAt(dash.meta)>Date.now())renderPools(salesRows(dash));
  else renderDaily();
};
$("seeTrack").onclick=()=>{openTab("backtest");$("futureStats").scrollIntoView()};
for(const id of ["tab-plans","skipped"]){
  $(id).onclick=e=>{
    const button=e.target.closest("button");
    if(button?.dataset.focus)focusMatch(button.dataset.focus);
    if(button?.matches("[data-single],[data-load-combo],[data-counter],[data-ttg-pick],[data-smart-parlay]"))loadPlan(button);
  };
}
new MutationObserver(()=>{
  const notice=$("detail").querySelector(".warn");
  if(notice && notice.textContent.startsWith("不作判断"))notice.prepend("情报调整　");
}).observe($("detail"),{childList:true});
document.addEventListener("visibilitychange",()=>{if(!document.hidden && state.dashboard)renderDaily()});

