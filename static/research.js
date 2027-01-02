const $=id=>document.getElementById(id);
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>"&#"+c.charCodeAt(0)+";");
const fmt=x=>x==null?"—":Number(x).toFixed(4);
const ts=v=>v?String(v).replace("T"," ").replace("+08:00",""):"未知";
const post=(url,v)=>api(url,{method:"POST",body:JSON.stringify(v)});
const opts=a=>a.map(x=>`<option>${esc(x)}</option>`).join("");
const dataOf=form=>Object.fromEntries(new FormData(form));
const kpi=(a,b,c)=>`<div class="kpi-card"><div class="kpi-label">${esc(a)}</div><div class="kpi-val">${esc(b)}</div><div class="kpi-sub">${esc(c)}</div></div>`;
function table(head,rows){
 return rows.length?`<div class="scroll"><table class="data-table"><thead><tr>${head.map(t=>`<th>${esc(t)}</th>`).join("")}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(x=>`<td>${esc(x)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`:'<p class="empty">暂无记录</p>';
}
function sideView(team,group){
 if(!group)return "";
 const chip=p=>`<span class="inj-chip tier-${p.tier}"><strong>${p.key_gk?"🧤一门 ":""}${esc(p.name)}</strong> · ${esc(p.pos)}<small>首发 ${p.starts}/${group.team_played} 轮 (${pct(p.start_rate,0)}) · ${esc(p.kind)}</small></span>`;
 return `<div class="inj-side"><b>${esc(team)} · 折损 ${group.impact_score.toFixed(2)}</b>
  <p>核心主力缺阵 ${group.core.length} 人</p><div class="inj-chips">${group.core.map(chip).join("")}</div>
  <p>常规轮换 ${group.rotation.length} 人</p><div class="inj-chips">${group.rotation.map(chip).join("")}</div>
  ${group.ghost_count?`<details class="ghost"><summary>已剔除 ${group.ghost_count} 名零首发、出场不超过 2 次的球员</summary>${group.ghost.map(chip).join("")}</details>`:""}</div>`;
}
function lineView(m,so){
 const line=so?.hhad_same_line, shape=so?.score_structure;
 if(Math.abs(m.goal_line)!==1||!m.fusion.hhad_weights)return "";
 if(!line?.raw_probs)return "<p>缺少同线历史，已回流市场。</p>";
 const p=line.raw_probs;
 return `<section class="line-view"><h3>让平 · ${esc(m.goal_line<0?m.home_team:m.away_team)}恰好净胜一球</h3>
 <p class="muted small">五年同赔同线 ${line.n} 场 · 有效样本 ${Math.round(line.n_eff)} · 双方进球取全部同赔样本</p>
 <div class="line-stats">${["让胜","让平","让负","双方进球"].map((k,i)=>`<span>${k}<b>${pct([p.H,p.D,p.A,shape.btts_rate][i])}</b></span>`).join("")}</div>
 <small>同赔半全场 · ${shape.top_hafu.map(([key,v])=>esc(key)+" "+pct(v)).join("　")||"暂无记录"}</small></section>`;
}
let selected=null;
function showDashboard({meta:m,matches}){
 const notice=$("syncNotice");
 const error=m.reason||"";
 const paired=m.sync;
 const cloud=m.relay;
 document.body.classList.toggle("research-cloud",!!cloud);
 const when=m.last_update_time?ts(m.last_update_time):"";
 $("lastUpdateText").textContent=when?"最近更新 "+when.slice(5,16):"尚未更新";
 let msg=error;
 if(cloud){
   const arCnt=(m.archive_5y?.completed_with_had||0).toLocaleString("zh-CN");
   msg+=(msg?"。":"")+(m.status==="离线"?"云端赛前快照已超期，请在已配对电脑打开 start.bat 刷新同步。":
      (m.status==="本机同步"?"本机实时同步在线 · ":"云端全量数据就绪 · ")+"在售 "+matches.length+" 场五维官方数据 · 五年历史有效样本 "+arCnt+" 场");
   msg+="　（云端为研究只读模式，记账与手工补录请用本机）";
 }else if(paired && paired.ok!==undefined){
   msg+=(msg?"。":"")+(paired.ok?"已同步到云端 · "+ts(paired.at)+" · "+paired.usable+" 场五维数据就绪，"+paired.fused+" 场已结合五年库":"云端同步暂缓 · "+(paired.reason||"连接重试中")+"，本机独立全量运行并自动重试。");
 }
 msg=msg||m.status+" · "+(when||"尚无成功采集")+" · "+matches.length+" 场";
 notice.textContent=msg;
 notice.hidden=!msg;
 notice.className=error||paired?.ok===false?"warn":"sync-ok";
 document.querySelectorAll('#tab-settings input, #tab-settings select, #tab-settings button')
   .forEach(el=>el.disabled=!!cloud);
 if(cloud && document.querySelector("#tab-ledger.active,#tab-personal.active"))openTab("scout");

 $("lastUpdateText").className=m.status==="离线"?"warn":"muted";
 const ar5=m.archive_5y;
 const enrCnt=matches.filter(x=>x.fundamentals?.goals_10?.available||x.fundamentals?.has_standings).length;
 const injMatches=matches.filter(x=>(x.fundamentals?.injuries?.total||0)>0||x.review.evidence.length>0).length;
 const injPlayers=matches.reduce((s,x)=>s+(x.fundamentals?.injuries?.total||0),0);
 const arKpi=ar5?.completed_with_had?kpi("五年体彩历史库",ar5.completed_with_had.toLocaleString("zh-CN")+" 场",(ar5.min_date||"")+" 至 "+(ar5.max_date||"")+" · "+ar5.leagues+" 联赛"):kpi("超过 24 小时未变",matches.filter(x=>x.review.age>1440).length,"以胜平负最后更新时间为准");
 $("summary").innerHTML=kpi("在售赛前场次",matches.length+" 场",m.leagues.length+" 个联赛 · 五维特征 "+enrCnt+"/"+matches.length)+arKpi+kpi("官方伤停与证据",injMatches+" 场","官方伤停 "+injPlayers+" 人 · 含公开登记")+kpi("已留档预测",m.archived,"定时和手动快照合计");
 const dates=m.dates.filter(day=>matches.some(x=>x.business_date===day));
 for(const id of ["day","scoutDay"]){
   const select=$(id), old=select.value;
   const keep=dates.includes(old)||(!old && select.options.length>1);
   select.innerHTML='<option value="">全部销售日</option>'+opts(dates);
   select.value=keep?old:(id==="day" && dates.length?dates[0]:"");
 }
 $("excluded").textContent=m.problems.map(x=>x.join(" · ")).join(" / ");
 fixtures();
}
function fixtures(){
 const query=$("find").value.trim().toLowerCase();
 const rows=(state.dashboard?.matches||[]).filter(m=>(!$("scoutDay").value||m.business_date===$("scoutDay").value)&&[m.match_num,m.league,m.home_team,m.away_team,m.match_id].join(" ").toLowerCase().includes(query));
 if(!rows.some(m=>m.match_id===selected))selected=rows[0]?.match_id;
 $("fixtures").innerHTML=rows.map(m=>{
  const fd=m.fundamentals||{}, injN=fd.injuries?.total||0, chg=fd.odds_track?.changes||0;
  const rkH=m.home_rank?`[${m.home_rank}]`:"", rkA=m.away_rank?`[${m.away_rank}]`:"";
  const tags=[
   fd.goals_10?.available?"积分·近10场":"",
   chg>0?`变盘${chg}次`:"",
   injN>0?`官方伤停${injN}人`:(m.review.evidence.length?`${m.review.evidence.length}条证据`:"官方0伤停"),
   m.review.age>1440?"赔率较旧":""
  ].filter(Boolean).join(" · ");
  return `<button class="fixture" data-id="${m.match_id}" aria-pressed="${selected===m.match_id}"><small>${esc(m.match_num)} · ${esc(m.league)}　${esc(m.match_date.slice(5))} ${esc(m.match_time.slice(0,5))}</small><strong>${esc(m.home_team)}${rkH?`<small class="rk">${esc(rkH)}</small>`:""} <span>vs</span> ${esc(m.away_team)}${rkA?`<small class="rk">${esc(rkA)}</small>`:""}</strong><small>${esc(tags)}</small></button>`;
 }).join("")||'<p class="empty">没有可展示的比赛</p>';
 if(!selected){$("detail").textContent="暂无符合条件的赛前数据，不作判断。";return}
 const m=state.matchesMap[selected],r=m.review,t=state.dashboard.meta,f=m.fusion;
 const {market,original,fusion:fusProb,same_odds:soProb,strength_5y:stProb}=r.probabilities;
 const dist=(p,title,hi=false,lbls=["主胜","平","客胜"])=>Array.isArray(p)&&p.length===3?`<div class="prob${hi?" prob-hi":""}"><div>${title}</div><div class="segments">${p.map((n,i)=>`<span style="width:${n*100}%" title="${pct(n)}"></span>`).join("")}</div><div class="legend">${p.map((n,i)=>lbls[i]+" "+pct(n)).join("　")}</div></div>`:"";
 const more=(key,labels)=>table(["结果",...labels],[...(fusProb?.[key]?[["v4.2 融合",...fusProb[key].map(v=>pct(v))]]:[]),...(original[key]?[["原模型",...original[key].map(v=>pct(v))]]:[]),...(market[key]?[["市场",...market[key].map(v=>pct(v))]]:[])]);
 let fusionHtml="";
 if(f){
  const ew=f.weights_effective, so=f.same_odds_detail, st=f.strength_detail;
  const baseArr=fusProb?.HAD||original.HAD||fusProb?.HHAD||original.HHAD||[1,0,0];
  const topIdx=baseArr.reduce((bi,v,i,a)=>v>a[bi]?i:bi,0);
  const wSegs=[["市场锚定",ew.market,"#3b82f6"],["五年同赔",ew.same_odds,"#10b981"],["五年战力",ew.strength_5y,"#f59e0b"],["盘口多池",ew.aux_surface,"#a855f7"]];
  const cohortRow=(lbl,c)=>c&&c.n?[lbl,c.n+" 场",pct(c.rates[0]),pct(c.rates[1]),pct(c.rates[2]),c.ci95?.[topIdx]?c.ci95[topIdx].map(v=>pct(v)).join(" – "):"—",(c.roi[topIdx]>=0?"+":"")+(c.roi[topIdx]*100).toFixed(1)+"%"]:[lbl,"0 场","—","—","—","—","—"];
  const gb=so?.goal_buckets||{};
  const gbTot=(gb["0-1"]||0)+(gb["2-3"]||0)+(gb["4-6"]||0)+(gb["7+"]||0);
  const gbTxt=gbTot?`同赔历史总进球分布：0-1球 ${pct(gb["0-1"]/gbTot,0)} · 2-3球 ${pct(gb["2-3"]/gbTot,0)} · 4-6球 ${pct(gb["4-6"]/gbTot,0)} · 7+球 ${pct(gb["7+"]/gbTot,0)}`:"";
  const tsTxt=so?.top_scores?.length?" · 常见比分 "+so.top_scores.map(([s,n])=>`${s}(${n}场)`).join(" / "):"";
  const sampleTbl=so?.samples?.length?`<details><summary>查看最近同赔体彩历史比赛明细（${so.samples.length} 场）</summary>${table(["日期","联赛","对阵","当时体彩胜/平/负","让球/单关","比分"],so.samples.map(s=>[s.date,s.league,s.home+" vs "+s.away,s.odds.map(v=>Number(v).toFixed(2)).join(" / "),(s.line>0?"+"+s.line:s.line)+(s.single?" · 单关":" · 串关"),s.ft]))}</details>`:"";
  fusionHtml=`<div class="weight-box">
   <div class="row-between"><small class="muted">本场动态权重分配（五年库截点 &lt; ${esc(f.before_date)}，共 ${f.corpus_size} 场历史样本）</small><small class="muted">核有效样本 N_eff=${so?.n_eff||0}${st?.available?` · 历史Elo ${st.home_elo} vs ${st.away_elo}`:""}</small></div>
   <div class="weight-bar">${wSegs.map(([n,v,c])=>`<span style="width:${v*100}%;background:${c}" title="${n} ${pct(v)}"></span>`).join("")}</div>
   <div class="weight-legend">${wSegs.map(([n,v,c])=>`<span><i style="background:${c}"></i>${n} ${pct(v,1)}</span>`).join("")}</div>
  </div>
  ${lineView(m,so)}
  <h3>体彩五年历史同赔同构参考</h3>
  <p class="muted">在体彩历史完赛库中检索去水隐含概率差 ≤${((so?.tight_tol||0.025)*100).toFixed(1)}% 的同赔场次，并分层对比相同让球线（${esc(m.goal_line_str)}）与单关属性（${m.pool_flags.HAD.single?"单关":"非单关"}）及同联赛样本。样本较少时自动按 κ=120 收缩回市场基准。</p>
  ${so?.cohorts?table(["同赔分层","匹配场次","主胜率","平局率","客胜率",["主胜","平局","客胜"][topIdx]+" 95% 区间","按当前赔率平注历史回报"],[
    cohortRow("全库同赔",so.cohorts.all),
    cohortRow("同让球 + 同单关",so.cohorts.structure),
    cohortRow("本联赛同赔 ("+m.league+")",so.cohorts.league)
  ]):'<p class="muted">暂无可用同赔样本</p>'}
  ${gbTxt?`<p class="muted small">${esc(gbTxt+tsTxt)}</p>`:""}
  ${sampleTbl}`;
 }
 const fd=m.fundamentals||{};
 let fundHtml="";
 if(fd.has_standings||fd.goals_10?.available||fd.odds_track?.ticks||fd.injuries?.total){
  const hs=fd.standings?.home, as=fd.standings?.away, g10=fd.goals_10||{}, rec=fd.records||{}, ot=fd.odds_track||{}, inj=fd.injuries||{home:[],away:[],total:0};
  const fmtSt=s=>s?`#${s.rank??"—"} · ${s.points??"—"}分（${s.played}场 ${s.w}胜${s.d}平${s.l}负${s.ppg!=null?" · 场均"+s.ppg.toFixed(2)+"分":""}）`:"暂无积分榜";
  const fRows=[];
  if(hs||as)fRows.push(["官方积分排名",fmtSt(hs),fmtSt(as)]);
  if(g10.available)fRows.push(["近10场场均进/失球",`进 ${g10.home_gf} / 失 ${g10.home_ga}`,`进 ${g10.away_gf} / 失 ${g10.away_ga}`]);
  if(rec.last10)fRows.push([`近期总战绩 (${rec.last10.n}场)`,`${rec.last10.home_wdl}${rec.last10.home_ratio?" ("+rec.last10.home_ratio+")":""}`,`${rec.last10.away_wdl}${rec.last10.away_ratio?" ("+rec.last10.away_ratio+")":""}`]);
  if(rec.venue10)fRows.push(["同主客近况",`主场 ${rec.venue10.home_wdl}`,`客场 ${rec.venue10.away_wdl}`]);
  if(rec.h2h)fRows.push([`同主客交锋 (${rec.h2h.n}场)`,`主队 ${rec.h2h.home_wdl}`,`客队 ${rec.h2h.away_wdl}`]);
  if(ot.open_had&&ot.current_had){
   const oStr=ot.open_had.map(v=>v.toFixed(2)).join(" / "), cStr=ot.current_had.map(v=>v.toFixed(2)).join(" / ");
   fRows.push(["胜平负初盘 → 即时盘",`初盘 ${oStr}`,`即时 ${cStr}（变动 ${ot.changes} 次）`]);
  }
  fundHtml=`<h3>体彩官方五维基本面 · 积分 · 近况 · 初即盘 · 伤停</h3>
  ${fRows.length?table(["对比维度",m.home_team+" (主)",m.away_team+" (客)"],fRows):""}
  <p class="muted small">观测 ${esc(ts(fd.observed_at))} · ${inj.available?`原始 ${inj.total_raw} 条，合并重复 ${inj.duplicate_filtered} 条，有效 ${inj.total_effective} 人`:"缺完整伤停快照，未调整"}</p>
  <div class="inj-grid">${sideView(m.home_team,inj.home_summary)}${sideView(m.away_team,inj.away_summary)}</div>`;
 }
 const primaryEv=r.evidence.filter(e=>e.published||e.origin!=="中国竞彩网");
 const autoEv=r.evidence.filter(e=>!e.published&&e.origin==="中国竞彩网");
 const renderEvCard=e=>`<div class="fact"><strong>${esc(e.type)} · ${esc(e.kind)} · ${esc(e.grade)} 级</strong>　<a href="${esc(e.url)}" target="_blank" rel="noopener noreferrer">${esc(e.origin)} ↗</a><p>${esc(e.summary)}</p><small>发布 ${esc(e.published||"未知")} · 采集 ${ts(e.observed)} · ${e.usable?"可核对":"仅供参考"}</small></div>`;
 const evBlock=(primaryEv.length?primaryEv.map(renderEvCard).join(""):'<p class="muted small">暂无俱乐部或媒体独立时间戳通报（官方伤停名单已展示于上方球探面板）。</p>')+(autoEv.length?`<details><summary>查看官方伤停接口原始核对记录（${autoEv.length} 条）</summary>${autoEv.map(renderEvCard).join("")}</details>`:"");
 $("detail").innerHTML=`<div class="eyebrow">⚽ ${esc(m.league)}　/　${esc(m.match_num)}　/　ID ${selected}</div>
 <h2>${esc(m.home_team)}${m.home_rank?`<small class="rk">[${m.home_rank}]</small>`:""} <span class="vs-pill">VS</span> ${esc(m.away_team)}${m.away_rank?`<small class="rk">[${m.away_rank}]</small>`:""}</h2>
 <p class="muted">销售日 ${esc(m.business_date)}　排定开赛 ${ts(r.scheduled)}　让球线 ${esc(m.goal_line_str)}　${(m.pool_flags.HAD?.single||m.pool_flags.HHAD?.single)?"支持单关":"串关"}</p>
 ${m.verdict?`<p class="verdict-banner stance-${esc(m.verdict.tone||'skip')}"><strong>【${esc(m.verdict.badge)}】</strong> ${esc(m.verdict.summary)}</p>`:""}
 <p class="warn">${esc(r.verdict)}${t.status==="离线"?" · 只读缓存":""}</p>
 ${m.trap?.reasons.length?`<p class="trap-mid">热门风险 ${m.trap.trap_score} 分 · ${esc(m.trap.reasons.map(x=>x.reason+" +"+x.points).join(" · "))}</p>`:""}
 <h3>${market.HAD?"胜平负概率与多源对照":`深盘让球 (${esc(m.goal_line_str)}) 概率与模型隐含胜平负`}</h3>
 ${market.HAD?`
 ${fusProb?.HAD?dist(fusProb.HAD,"五年融合",true):""}
 ${dist(market.HAD,"体彩去水")}
 ${soProb?.HAD?dist(soProb.HAD,"五年同赔"):""}
 ${stProb?.HAD?dist(stProb.HAD,"五年战力"):""}
 ${dist(original.HAD,"多池盘口")}
 `:`
 ${fusProb?.HHAD?dist(fusProb.HHAD,`让球融合(${esc(m.goal_line_str)})`,true,["让胜","让平","让负"]):""}
 ${market.HHAD?dist(market.HHAD,`让球去水(${esc(m.goal_line_str)})`,false,["让胜","让平","让负"]):""}
 ${fusProb?.HAD_IMPLIED?dist(fusProb.HAD_IMPLIED,"隐含胜平负"):""}
 ${stProb?.HAD?dist(stProb.HAD,"五年战力"):""}
 `}
 <p class="muted">融合模型首位以外的概率合计 ${pct(r.uncertainty)}。历史同赔与战力仅修正定价系统偏差，不保证单场盈亏。</p>
 ${fusionHtml}
 ${(() => {
   const ext = m.external;
   if (!ext || (!ext.available && !ext.fatigue?.available)) return "";
   const eo = ext.ext_odds || {};
   const clv = ext.clv || {};
   const xg = ext.xg_proxy || {};
   const wx = ext.weather || {};
   const fat = ext.fatigue || {};
   const lu = ext.lineup || {};
   const rows = [];
   if (eo.available) {
     const hadTxt = eo.p_ext_had ? `主${pct(eo.p_ext_had[0])} / 平${pct(eo.p_ext_had[1])} / 客${pct(eo.p_ext_had[2])}` : "—";
     const ouTxt = eo.over_under != null ? `大小球 ${eo.over_under}（隐含 ${eo.ext_mu_total ?? "—"} 球）` : "";
     const clvTxt = clv.available && clv.best_code ? `最佳跨市错价 ${clv.best_code}: ${(clv.best_edge >= 0 ? "+" : "")}${pct(clv.best_edge)}` : "";
     rows.push(`<div><b>外盘参照（${esc(eo.provider || "外盘")}）</b>：${hadTxt}${ouTxt ? " · " + ouTxt : ""}${clvTxt ? " · " + clvTxt : ""}</div>`);
   }
   if (xg.available && xg.home && xg.away) {
     rows.push(`<div><b>近3场射门质量 s-xG</b>：主 ${xg.home.xg_for}/${xg.home.xg_against}（运气差 ${xg.home.luck_total >= 0 ? "+" : ""}${xg.home.luck_total}） vs 客 ${xg.away.xg_for}/${xg.away.xg_against}（运气差 ${xg.away.luck_total >= 0 ? "+" : ""}${xg.away.luck_total}） · 预期合球 ${xg.mu_xg}</div>`);
   }
   if (fat.available) {
     rows.push(`<div><b>赛程体能</b>：主休 ${fat.home_rest_days ?? "—"} 天（14天${fat.home_games_14d}场） vs 客休 ${fat.away_rest_days ?? "—"} 天（14天${fat.away_games_14d}场）${fat.summary ? " · " + esc(fat.summary) : ""}</div>`);
   }
   if (wx.available) {
     rows.push(`<div><b>开球天气（${esc(wx.city || "")}）</b>：${wx.temp_c ?? "—"}°C · 降水 ${wx.precip_mm}mm/h · 风速 ${wx.wind_kmh}km/h · ${esc(wx.label || "")}（进球系数 ×${wx.mult}）</div>`);
   }
   if (lu.confirmed) {
     rows.push(`<div><b>官方临场首发</b>：主(${esc(lu.home_formation || "11人")}) ${esc((lu.home_starters || []).slice(0, 6).join("、"))}… ｜ 客(${esc(lu.away_formation || "11人")}) ${esc((lu.away_starters || []).slice(0, 6).join("、"))}…</div>`);
   }
   return rows.length ? `<div class="ext-intel-box"><h3>多源外盘与临场情报（v5.0）</h3>${rows.join("")}</div>` : "";
 })()}
 ${fundHtml}
 <details><summary>净胜球、总进球与三项让球概率明细</summary>
 ${more("NET",["≤−3","−2","−1","0","+1","+2","≥+3"])}<small>市场净胜球用比分近似，胜负其他分别归入两端。</small>
 ${original.TTG?more("TTG",["0","1","2","3","4","5","6","7+"]):"总进球缺失"}
 ${original.HHAD?more("HHAD",["让胜 "+esc(m.goal_line_str),"让平","让负"]):"三项让球缺失"}</details>
 <div class="section-header"><h3>赛前情报与来源核验</h3><button class="btn btn-ghost btn-sm" id="injuries">核对体彩伤停名单</button></div>${evBlock}
 ${r.conflicts.length?'<p class="warn">冲突 '+esc(r.conflicts.join("、"))+'</p>':""}
 <details><summary>登记公开证据</summary><form class="formline" id="evidence">
 <label>原始发布者<input name="origin" required></label><label>原文网址<input name="url" type="url" required placeholder="https://"></label>
 <label>发布时间（北京时间）<input name="published" type="datetime-local" required></label>
 <label>类别<select name="type">${opts(["伤停","阵容","赛程","教练","管理层","球队状态","球迷抗议","停赛"])}</select></label>
 <label>性质<select name="kind">${opts(["事实","专业观点","球迷观点","传闻"])}</select></label>
 <label>来源等级<select name="grade">${opts(["C","B","A"])}</select></label>
 <label>同一事件用同一标题<input name="claim" required></label>
 <label>立场<select name="stance">${opts(["待核实","确认","否认"])}</select></label>
 <label>摘要<input name="summary" required></label><button class="btn btn-primary">登记证据</button></form>
 <p class="muted">A 为官方一手，B 为权威二手，C 只作线索。转载请填同一原始发布者。证据不直接调整概率。</p></details>
 <div class="source">体彩官方五维 A 级接口 · getMatchCalculatorV1 / getFixedBonusV1 / getMatchFeatureV1 / getMatchTablesV1 / getInjurySuspensionV1 · 胜平负更新 ${ts(r.latest)}<br>输入截点 ${ts(t.last_update_time)} · ${esc(t.version)} · 五年历史库 ${(t.archive_5y?.completed_with_had||0).toLocaleString("zh-CN")} 场完赛样本</div>`;
 if(t.relay){
   $("injuries").hidden=true;
   $("evidence").closest("details").hidden=true;
   return;
 }
 $("injuries").onclick=async e=>{const btn=e.target;btn.disabled=true;try{const r=await post("/api/match/"+selected+"/injuries",{});toast(r.message);await loadDashboard(true)}finally{btn.disabled=false}};
 $("evidence").onsubmit=async e=>{e.preventDefault();const d=dataOf(e.target);d.published+=(d.published.length===16?":00":"")+"+08:00";await post("/api/match/"+selected+"/evidence",d);toast("已登记，正在刷新");await loadDashboard(true)};
}
$("fixtures").onclick=e=>{const b=e.target.closest("button");if(b){selected=+b.dataset.id;fixtures();if(innerWidth<850)$("detail").scrollIntoView()}};
$("scoutDay").onchange=fixtures;
$("find").oninput=fixtures;
function focusMatch(id){
 const match=state.matchesMap[id];
 if(!match)return toast("该场次已更新，请刷新赛程。");
 openTab("scout");
 $("scoutDay").value="";
 $("find").value="";
 selected=match.match_id;
 fixtures();
 const active=$("fixtures").querySelector('[aria-pressed="true"]');
 if(active)$("fixtures").scrollTop=active.offsetTop-$("fixtures").firstElementChild.offsetTop;
 $("detail").focus({preventScroll:true});
 $("detail").scrollIntoView({behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"instant":"smooth"});
}
function showFixture(id){focusMatch(id)}
let report;
async function loadReport(){
 const split=$("split").value;
 const d=await api("/api/backtest?split="+split);
 if(split!==$("split").value)return;
 report=d;renderScore(true);
}
function renderScore(reset=false){
 if(!report)return;
 const s=report.scores[$("slot").value],pool=$("pool").value;
 if(reset)$("group").innerHTML='<option value="ALL">各自可用样本</option><option value="COMMON">三模型共同样本</option>'+opts(Object.keys(s.metrics).filter(x=>!["ALL","COMMON"].includes(x)));
 const g=s.metrics[$("group").value]||{};
 const names={market:"体彩市场",original:"原模型",penaltyblog:"Penaltyblog",intel:"情报版"};
 const rows=Object.entries(names).map(([key,name])=>{
  const a=g[key]?.[pool];
  return [name,a?.n||0,fmt(a?.brier),fmt(a?.logloss),fmt(a?.ece),a?.ci95?a.ci95[0].map(fmt).join(" – "):"—",a?.ci95?a.ci95[1].map(fmt).join(" – "):"—"];
 });
 $("score").innerHTML=`<p class="warn">所选时段胜平负覆盖 ${s.predicted} / ${s.completed}（${pct(s.coverage)}） · 同期情报缺失，情报版全部弃权</p>
 <p>${esc(Object.entries(s.missing).map(([k,v])=>k+" "+v).join("　"))}　赔率年龄中位数 ${Math.round(s.age_median_min)} 分钟，超过一天 ${s.age_over_24h} 场。</p>
 ${table(["版本","样本","Brier","Log Loss","校准误差","Brier 95% 区间","Log Loss 95% 区间"],rows)}
 <p class="muted">三项误差均越低越好。比较模型请选择共同样本。分组只包含有预测的联赛。净胜球市场值为比分近似。区间按销售日重抽，样本较少时不稳定。</p>
 <p class="muted">历史回放无法证明当时在售或实际开球时刻。测试段包含此前复盘的 34 场。封存于 ${ts(report.seal.locked)}，评分于 ${ts(report.opened)}。</p>
 <details><summary>逐场核对 · 全分段有预测的场次</summary>${table(["场次 ID","全场","市场首项","原模型首项","开源首项"],s.audit.map(a=>[a.id,a.ft,...["market","original","penaltyblog"].map(x=>a.hit[x]?.[pool]===undefined?"—":a.hit[x][pool]?"对":"错")]))}</details>`;
}
$("split").onchange=loadReport;$("slot").onchange=()=>renderScore(true);
$("pool").onchange=$("group").onchange=()=>renderScore();
async function loadArchive(){
 const a=await api("/api/archive");
 $("archive").innerHTML=table(["序号","场次","时段","预测时间","封存摘要","比分","原模型首项"],a.rows.map(([id,mid,k,t,h,r])=>[id,mid,k==="manual"?"手动":k,ts(t),h.slice(0,12),r?JSON.parse(r).ft:"待核对",r?(JSON.parse(r).scores.original.hit?"对":"错"):"—"]));
 $("tags").innerHTML=table(["场次","分类","来源","记录时间"],a.tags);
 if(typeof updateDailyStats==="function")updateDailyStats(a.daily_stats);
}
$("tag").onsubmit=async e=>{e.preventDefault();await post("/api/classify",dataOf(e.target));await loadArchive();toast("已追加观察")};
$("review").onclick=async()=>{const d=await post("/api/archive",{});toast("新增核对 "+d.added+" 条");await loadArchive()};
const entry=$("entry");
function freshId(){entry.elements.id.value="E"+Array.from(crypto.getRandomValues(new Uint8Array(14)),i=>String.fromCharCode(65+i%26)).join("")}
freshId();entry.elements.date.value=new Date(Date.now()+28800000).toISOString().slice(0,10);
entry.elements.kind.onchange=()=>{if(entry.elements.kind.value==="冲正"){entry.elements.source.value="更正";entry.elements.amount.value="0"}else entry.elements.source.value="手工核对"};
async function loadPersonal(){
 const data=await api("/api/personal");
 $("balances").innerHTML=Object.entries(data.balances).map(([cur,b])=>`<h3>${cur}</h3><div class="kpi-strip">${kpi("期末余额",b.closing,"期初 "+b.opening)}${kpi("已结净损益",b.settled_net,"含待结的现金净流量 "+b.net)}${kpi("支出毛额",b.paid,"个人预算 "+b.budget)}${kpi("返还毛额",b.returned,"另有取消退款 "+b.refund)}</div>`).join("")||'<p class="empty">个人账本为空，可以先记录期初余额。</p>';
 $("journal").innerHTML=table(["日期","流水号","币种","类别","录入额","状态","净变动","变动前","变动后","关联","来源","凭证别名"],data.events.reverse().map(e=>[e.date,e.id,e.currency,e.kind,e.amount,e.reversed?"已冲正":data.tickets[e.id]?.status||(e.kind==="支出"?"已冲正":"—"),e.delta,e.before,e.after,e.ref,e.source,e.receipt]));
}
entry.onsubmit=async e=>{
 e.preventDefault();$("addEntry").disabled=true;
 try{const d=await post("/api/personal",dataOf(entry));toast(d.added?"已记录":"重复流水未添加");entry.elements.amount.value="";entry.elements.receipt.value="";freshId();await loadPersonal()}finally{$("addEntry").disabled=false}
};
$("import").onclick=async()=>{const file=$("restore").files[0];if(!file)return toast("请先选择完整 CSV");const r=await post("/api/personal/import",{csv:await file.text()});toast("新增 "+r.added+" 条，已跳过重复流水");await loadPersonal()};
window.addEventListener("unhandledrejection",e=>toast(e.reason?.message||"操作未完成"));

