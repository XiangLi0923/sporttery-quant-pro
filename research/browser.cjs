const {chromium}=require('../match-replay/ui-check/node_modules/playwright-core');
const assert=require('node:assert/strict');
const path=require('node:path');
const base=process.env.SQ_TEST_URL||'http://127.0.0.1:5058';
assert.match(base,/^http:\/\/127\.0\.0\.1:\d+$/);
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true});
 try {
  const p=await browser.newPage({viewport:{width:1366,height:900}});
  p.setDefaultTimeout(25000);
  p.setDefaultNavigationTimeout(30000);
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  p.on('response',r=>{if(r.status()>=400&&!r.url().includes('favicon'))errors.push(r.url()+': '+r.status())});
  p.on('console',msg=>{if(msg.type()==="error")errors.push(msg.text())});
  p.on('requestfailed',req=>errors.push(req.url()+': '+req.failure().errorText));
  const loaded=p.waitForResponse(r=>r.url().includes('/api/dashboard?'));
  await p.goto(base+'/');
  const data=await (await loaded).json();
  const main=['plans','calculator','backoffice'];
  const sub=['scout','backtest','ledger','settings','personal'];
  const tab=async name=>{
   if(sub.includes(name) && !await p.isVisible('#tab-backoffice'))await tab('backoffice');
   await p.click('[data-tab="'+name+'"]');
   await p.waitForSelector('#tab-'+name+'.active');
  };
  const shot=name=>p.screenshot({path:path.join('reports','v41-'+name+'.png'),animations:'disabled'});
  const cleanHome=async()=>{
   const text=await p.innerText('#tab-plans');
   assert.doesNotMatch(text,/N_eff|κ\s*=|Elo|Brier|Log\s*Loss|ECE|getMatchCalculatorV1|getFixedBonusV1|getMatchFeatureV1|getMatchTablesV1|getInjurySuspensionV1|首次记录|旧版验证集|动态权重|保本需|有效样本|\bEV\b|undefined|NaN/i);
   assert.match(text,/不存在100%稳赚或必中方案，仅供赛前模拟参考/);
  };
  const nav=async()=>{
   assert.deepEqual(await p.locator('#mainNav button:visible').evaluateAll(bs=>bs.map(b=>b.dataset.tab)),main);
   assert.equal(await p.locator('#mainNav button').count(),3);
   assert.equal(await p.innerText('.badge-pro'),'v4.3.0');
   assert.deepEqual(await p.locator('#backofficeNav button').evaluateAll(bs=>bs.map(b=>b.dataset.tab)),sub);
  };
  await p.waitForSelector('#tab-plans.active #allPoolsBoard [data-match]');
  await nav();
  await cleanHome();
  assert.equal(await p.locator('#tab-plans :is(#syncNotice,#summary,#detail,#fixtures,#selectionRules)').count(),0);
  const dayOpts=await p.locator('#day option').evaluateAll(o=>o.map(x=>x.value).filter(Boolean));
  assert.ok(dayOpts.length);
  assert.equal(await p.inputValue('#day'),dayOpts[0]);
  assert.match(await p.innerText('#lastUpdateText'),/最近更新 \d\d-\d\d \d\d:\d\d/);
  console.log('v4.1',data.meta.status,dayOpts,'matches',data.matches.length,'nav=3');
  await p.evaluate(async()=>{await document.fonts.ready; await Promise.all(document.getAnimations().filter(a=>a.effect.getTiming().iterations!==Infinity).map(a=>a.finished))});
  await p.waitForTimeout(300);
  await shot('desktop');
  for(const asset of ['/manifest.webmanifest','/sw.js','/static/icon-192.png']){
   const res=await p.request.get(base+asset);
   assert.equal(res.status(),200);
   if(asset==='/sw.js')assert.match(await res.text(),/sporttery-pitch-v4\.3\.0/);
  }
  const combos=await p.innerText('#weekendCombos');
  for(const token of ['稳胆 2串1','让球博弈 2串1','小注高倍 3串1','全中概率','未中风险','含体彩抽水预期回报','至少中一注','全空'])assert.ok(combos.includes(token),token);
  assert.equal(await p.locator('.combo-card').count(),3);
  for(const meter of await p.locator('.combo-meter-box').all()){
   const [hit,miss]=await meter.locator('strong').allTextContents();
   assert.equal(Math.round(parseFloat(hit)*10)+Math.round(parseFloat(miss)*10),1000);
  }
  for(const [selector,n,label] of [['[data-load-combo="0"]',2,'2串1'],['[data-load-combo="1"]',2,'2串1'],
    ['[data-load-combo="2"]:not([data-cover])',3,'3串1'],['[data-load-combo][data-cover="1"]',3,'3串4']]){
   await p.click(selector);
   await p.waitForSelector('#tab-calculator.active');
   await p.waitForFunction(([n,label])=>document.querySelectorAll('#slipLegs .slip-leg').length===n &&
     document.querySelector('#passTypePills .active')?.textContent===label &&
     document.querySelector('#slipMetrics').innerText.includes('期望回报'),[n,label]);
   if(label==='3串4')assert.match(await p.innerText('#slipMetrics'),/4 注.*8/);
   await p.click('#btnClearSlip');
   await tab('plans');
  }
  const checkFocus=async button=>{
   const id=await button.getAttribute('data-focus')||await button.getAttribute('data-info');
   await button.click();
   assert.ok(await p.isVisible('#tab-backoffice.active #tab-scout.active'));
   assert.equal(await p.locator('#mainNav .active').getAttribute('data-tab'),'backoffice');
   assert.equal(await p.inputValue('#scoutDay'),'');
   assert.equal(await p.inputValue('#find'),'');
   assert.equal(await p.locator('.fixture[aria-pressed="true"]').getAttribute('data-id'),id);
   assert.ok((await p.innerText('#detail')).includes('ID '+id));
   assert.doesNotMatch(await p.innerText('#detail'),/undefined|NaN/);
  };
  const rows=p.locator('#allPoolsBoard [data-match]');
  for(const day of [...dayOpts,'']){
   await p.selectOption('#day',day);
   await cleanHome();
   const matches=data.matches.filter(m=>!day||m.business_date===day);
   assert.equal(await rows.count(),matches.length);
   const daily=await p.innerText('#daily');
   if(!day)assert.match(daily,/请选择一个销售日/);
   else if(data.decision.days[day].pick){
    assert.match(daily,/预计命中率 .*落空风险/);
    assert.match(daily,/含体彩抽水预期回报/);
   }else assert.match(daily,/本日单场稳胆暂空/);
   const risk=matches.filter(m=>['HIGH','MEDIUM'].includes(m.trap?.level)).sort((a,b)=>b.trap.trap_score-a.trap.trap_score).slice(0,4);
   assert.deepEqual(await p.locator('#trapBoard [data-focus]').evaluateAll(bs=>bs.map(b=>+b.dataset.focus)),risk.map(m=>m.match_id));
   if(!risk.length)assert.match(await p.innerText('#trapBoard'),/暂无触发/);
   for(const card of await p.locator('.trap-card').all())assert.match(await card.innerText(),/💡 防 .*@\d+\.\d\d/);
  }
  const poolNames=['HAD','HHAD','TTG','CRS','HAFU'];
  const contents=await rows.evaluateAll(nodes=>nodes.map(row=>({id:+row.dataset.match,
    slots:Object.fromEntries([...row.querySelectorAll('[data-pool]')].map(el=>[el.dataset.pool,el.innerText]))})));
  let full=0;
  for(const {id,slots} of contents){
   const m=data.matches.find(x=>x.match_id===id);
   assert.deepEqual(Object.keys(slots),poolNames);
   const pools=m.analysis.pools;
   if(!poolNames.every(k=>pools[k].length && m.pool_flags[k].status==='Selling'))continue;
   full++;
   const top=k=>[...pools[k]].sort((a,b)=>b.model_prob-a.model_prob);
   for(const k of ['HAD','HHAD']){
    const o=top(k)[0];
    assert.ok(slots[k].includes(o.label+' @'+o.odds.toFixed(2)),slots[k]);
   }
   const d=pools.HHAD.find(o=>o.code==='D')?.model_prob;
   const hist=m.fusion?.same_odds_detail?.hhad_same_line?.raw_probs?.D;
   assert.equal(slots.HHAD.includes('防让平'),Math.abs(m.goal_line)===1 && (d>=.245||hist>=.255));
   assert.equal(slots.HAD.includes('防冷'),m.trap?.level==='HIGH' && m.trap.fav_side===top('HAD')[0].code);
   assert.match(slots.TTG,/球.*合\d+%/);
   for(const o of top('TTG').slice(0,2))assert.ok(slots.TTG.split('(')[0].includes(o.code.slice(1)));
   for(const o of top('CRS').filter(o=>o.label.includes(':')).slice(0,2))assert.ok(slots.CRS.includes(o.label+' @'+o.odds.toFixed(2)));
   for(const o of top('HAFU').slice(0,2))assert.ok(slots.HAFU.includes(o.label));
  }
  assert.ok(full>0);
  const risk=p.locator('.trap-card [data-focus]').first();
  console.log('five pools',full,'traps',await p.locator('.trap-card').count(),'gold',await p.locator('.draw-alert').count(),'combos 2+2+3 & 3x4');
  if(await risk.count()){await checkFocus(risk);await tab('plans')}
  await checkFocus(p.locator('.combo-leg').last());
  await tab('plans');
  const picked=dayOpts.find(day=>data.decision.days[day].pick);
  if(picked){
   await p.selectOption('#day',picked);
   await p.click('[data-single]');
   await p.waitForSelector('#tab-calculator.active .slip-leg');
   assert.equal(await p.locator('.slip-leg').count(),1);
   await p.waitForFunction(()=>/期望回报|暂无可用单关/.test(document.querySelector('#slipMetrics').textContent));
   await p.click('#btnClearSlip');
   await tab('plans');
   await checkFocus(p.locator('#daily [data-focus]'));
   await tab('plans');
  }
  const demo=data.matches.find(m=>m.match_id===2043696)||
   data.matches.find(m=>m.fundamentals.injuries?.available && m.fundamentals.injuries?.home_summary?.ghost_count);
  assert.ok(demo,'need fixture with full injury data');
  await tab('backoffice');
  await p.selectOption('#scoutDay',dayOpts.find(day=>day!==demo.business_date)||dayOpts[0]);
  await p.fill('#find','no-match');
  await tab('plans');
  await p.selectOption('#day',demo.business_date);
  await p.fill('#poolSearch',demo.match_num);
  assert.equal(await rows.count(),1);
  await checkFocus(rows.locator('[data-focus]'));
  assert.equal(await p.inputValue('#day'),demo.business_date);
  assert.equal(await p.locator('#detail .inj-side').count(),2);
  const detail=await p.innerText('#detail');
  for(const t of ['体彩官方五维基本面','核心主力缺阵','常规轮换','体彩五年历史同赔同构参考','本场动态权重分配'])assert.ok(detail.includes(t),t);
  assert.match(detail,/官方积分排名|近10场场均进\/失球/);
  if(demo.match_id===2043696)assert.match(await p.textContent('#detail'),/阿劳霍|Araújo/);
  assert.ok(await p.locator('#detail .ghost').count()>0);
  assert.equal(await p.locator('#evidence').count(),1);
  await p.evaluate(()=>window.scrollTo(0,0));
  await p.waitForTimeout(350);
  await shot('backoffice');
  await p.locator('#detail summary').first().click();
  assert.ok(await p.locator('#detail table').count()>=2);
  await p.locator('#detail summary').first().click();
  await p.click('#selectionRules summary');
  assert.match(await p.innerText('#selectionRules'),/首次记录/);
  const skip=p.locator('#skipped .skip').first();
  if(await skip.count())await checkFocus(skip);
  await p.click('#seeTrack');
  await p.waitForSelector('#futureStats table');
  await p.waitForSelector('#score table');
  const trackText=await p.innerText('#futureStats');
  assert.match(trackText,/首次判断跟踪/);
  assert.match(trackText,/五年多源动态权重寻优/);
  assert.match(trackText,/8123/);
  assert.match(trackText,/13 \/ 16/);
  assert.match(trackText,/4 \/ 7/);
  assert.match(await p.innerText('#score'),/62 \/ 108/);
  await p.selectOption('#slot','T60');
  assert.match(await p.innerText('#score'),/16 \/ 108/);
  await p.selectOption('#group','COMMON'); await p.selectOption('#pool','NET');
  console.log((await p.innerText('#score')).slice(0,240));
  await tab('calculator');
  const lastInfo=p.locator('#matchCardsList [data-info]').last();
  await checkFocus(lastInfo);
  await tab('calculator');
  await p.locator('.odd-cell-top').first().click();
  await p.locator('.match-card').nth(1).locator('.odd-cell-top').first().click();
  const pair=p.locator('#passTypePills button').filter({hasText:'2串1'});
  if(!await pair.evaluate(x=>x.classList.contains('active')))await pair.click();
  const one=p.locator('#passTypePills .active').filter({hasText:'单关'});
  if(await one.count())await one.click();
  await p.waitForFunction(()=>document.querySelector('#slipMetrics').innerText.includes('期望回报') && document.querySelectorAll('.slip-leg').length===2 && document.querySelector('.pass-pills .active').textContent==='2串1');
  console.log(await p.innerText('#slipMetrics'));
  await p.click('#btnClearSlip');
  await tab('ledger');await p.waitForSelector('#ledgerKpis .kpi-card');
  await tab('settings');await p.waitForSelector('#cfg_w_same_odds');await p.waitForSelector('#cfg_w_strength_5y');await p.waitForSelector('#cfg_dc_rho');
  await tab('personal');await p.waitForSelector('#entry');
  await p.waitForFunction(()=>document.querySelector('#balances').textContent.length>0);
  assert.equal(await p.locator('input[type=password]').count(),0);
  await tab('plans');
  await p.fill('#poolSearch','');
  await p.selectOption('#day',dayOpts[0]);
  for(const [width,height] of [[1366,900],[390,844]]){
   await p.setViewportSize({width,height});
   await nav();
   const widths={};
   for(const name of ['plans','calculator',...sub]){
    await tab(name);
    if(name==='plans'){
     await cleanHome();
     await p.evaluate(()=>window.scrollTo(0,0));
     if(width===390)await shot('mobile');
     assert.equal(await rows.first().evaluate(row=>getComputedStyle(row).gridTemplateColumns.split(' ').length),width===390?2:7);
     await rows.first().scrollIntoViewIfNeeded();
     await shot(width===390?'mobile-pools':'desktop-pools');
    }
    if(name==='backtest')await p.waitForSelector('#score table');
    if(name==='personal')await p.waitForFunction(()=>document.querySelector('#balances').textContent.length);
    if(name==='ledger')await p.waitForSelector('#ledgerKpis .kpi-card');
    assert.doesNotMatch(await p.innerText('body'),/undefined|NaN/);
    widths[name]=await p.evaluate(()=>document.documentElement.scrollWidth);
    assert.ok(widths[name]<=width,name+' overflow '+widths[name]);
   }
   console.log(width,height,JSON.stringify(widths));
   await tab('plans');
   await tab('backoffice');
   assert.ok(await p.isVisible('#tab-personal.active'));
   await tab('plans');
  }
  if(await risk.count()){
   await checkFocus(risk);
   assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=390));
  }
  // Local UI-only cases. Reuse the observed response without contacting Render.
  const sample=structuredClone(data);
  sample.meta.relay=true;
  const day=dayOpts[0];
  sample.decision.days[day].pick=null;
  sample.matches.forEach(m=>m.trap=null);
  const missing=sample.matches.find(m=>m.business_date===day);
  missing.pool_flags.TTG.status='Stopped';
  await p.route('**/api/dashboard?*',route=>route.fulfill({json:sample}));
  await p.reload();
  await p.waitForSelector('body.research-cloud #allPoolsBoard article');
  assert.equal(await p.isVisible('#syncNotice'),false);
  await cleanHome();
  assert.match(await p.innerText('#daily'),/本日单场稳胆暂空/);
  assert.match(await p.innerText('[data-match="'+missing.match_id+'"] [data-pool="TTG"]'),/暂未开售/);
  assert.match(await p.innerText('#trapBoard'),/暂无触发/);
  await tab('backoffice');
  for(const name of ['personal','ledger']){
   assert.equal(await p.isVisible('[data-tab="'+name+'"]'),false);
   await p.evaluate(name=>openTab(name),name);
   assert.ok(await p.isVisible('#tab-scout.active'));
  }
  assert.ok(await p.isVisible('#syncNotice'));
  assert.equal(await p.isVisible('#injuries'),false);
  assert.equal(await p.isVisible('#evidence'),false);
  await tab('settings');
  assert.equal(await p.locator('#tab-settings :is(input,button,select):enabled').count(),0);
  await tab('plans');
  sample.meta.status='离线';
  sample.meta.reason='getMatchCalculatorV1';
  await p.click('#btnRefresh');
  await p.waitForSelector('#planNotice:visible');
  await cleanHome();
  assert.equal(await p.locator('#tab-plans [data-focus],#tab-plans [data-load-combo]').count(),0);
  console.log('cloud read-only + empty + offline (local fixtures), errors',errors);
  assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
