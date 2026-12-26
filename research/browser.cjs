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
  await p.goto(base+'/');
  const tab=name=>p.click('[data-tab="'+name+'"]');
  await p.waitForSelector('.fixture');
  await p.waitForSelector('#daily .daily-title');
  await p.waitForTimeout(250);
  const shot=name=>p.screenshot({path:path.join('reports','v4-'+name+'.png')});
  await shot('desktop');
  console.log(await p.title(),await p.innerText('#lastUpdateText'),await p.locator('.fixture').count());
  const dayOpts=await p.locator('#day option').evaluateAll(o=>o.map(x=>x.value).filter(Boolean));
  assert.ok(dayOpts.length>=1,'expected at least one sales day');
  assert.equal(await p.locator('#day').inputValue(),dayOpts[0]);
  console.log('v4 panels',await p.locator('.trap-strip button').count(),await p.locator('.combo-card').count(),await p.locator('[data-cover]').count());
  assert.match(await p.innerText('.brand-title'),/v4.0.0/);
  const dailyText=await p.innerText('#daily');
  assert.doesNotMatch(await p.innerText('body'),/undefined|NaN/);
  assert.doesNotMatch(dailyText,/undefined|NaN/);
  assert.match(dailyText,/五年库|五年同赔/);
  // Verify PWA manifest & service worker & weekend combos
  const mf=await p.request.get(base+'/manifest.webmanifest');
  assert.equal(mf.status(),200);
  const sw=await p.request.get(base+'/sw.js');
  assert.equal(sw.status(),200);
  const ic=await p.request.get(base+'/static/icon-192.png');
  assert.equal(ic.status(),200);
  if(await p.locator('#weekendCombos .combo-card').count()>=1){
   const comboTxt=await p.innerText('#weekendCombos');
   assert.match(comboTxt,/全中概率/);
   assert.match(comboTxt,/未中风险/);
   assert.match(comboTxt,/不存在100%稳赚/);
   const normal=p.locator('[data-load-combo="0"]:not([data-cover])');
   const count=await normal.locator('..').locator('.combo-leg').count();
   await normal.click();
   await p.waitForSelector('#tab-calculator.active');
   await p.waitForFunction(n=>document.querySelectorAll('#slipLegs .slip-leg').length===n && document.querySelector('#slipMetrics').innerText.includes('期望回报'),count);
   await p.click('#btnClearSlip');
   await tab('plans');
   const cover=p.locator('[data-cover]');
   if(await cover.count()){
    await cover.click();
    await p.waitForFunction(()=>document.querySelectorAll('#slipLegs .slip-leg').length===3 &&
      document.querySelector('#passTypePills .active')?.textContent==='3串4' &&
      document.querySelector('#slipMetrics').innerText.includes('期望回报'));
    console.log('cover',await p.innerText('#slipMetrics'));
   }else{
    await normal.click();
   }
   await p.click('#btnClearSlip');
   await tab('plans');
  }
  if(dayOpts.length>=2){
   await p.selectOption('#day',dayOpts[1]);
   await p.waitForSelector('#daily .daily-title');
   const day2Text=await p.innerText('#daily');
   assert.notEqual(day2Text,dailyText);
   await p.selectOption('#day','');
   assert.match(await p.innerText('#daily'),/请选择一个销售日/);
   await p.selectOption('#day',dayOpts[0]);
   await p.waitForSelector('#daily .daily-title');
  }
  await p.locator('#daily details summary').click();
  const skipBtn=p.locator('#daily .skip').first();
  if(await skipBtn.count()){
   const skipId=await skipBtn.getAttribute('data-focus');
   await skipBtn.click();
   assert.equal(await p.locator('.fixture[aria-pressed="true"]').getAttribute('data-id'),skipId);
  }
  const pickBtn=p.locator('#daily .daily-link[data-focus]');
  if(await pickBtn.count()){
   const pickId=await pickBtn.getAttribute('data-focus');
   await pickBtn.click();
   assert.equal(await p.locator('.fixture[aria-pressed="true"]').getAttribute('data-id'),pickId);
  }
  const demo=p.locator('[data-id="2043696"]');
  if(await demo.count()){
   await demo.click();
   const detTxt=await p.innerText('#detail');
   assert.doesNotMatch(detTxt,/undefined|NaN/);
   assert.match(await p.locator('#detail').textContent(),/阿劳霍|Araújo/);
   assert.ok(await p.locator('#detail .inj-side').count()===2);
   await p.locator('#detail .inj-grid').scrollIntoViewIfNeeded();
   await shot('injury');
   assert.match(detTxt,/体彩官方五维基本面/);
   assert.match(detTxt,/官方积分排名|近10场场均进\/失球/);
   assert.match(detTxt,/体彩五年历史同赔同构参考/);
   assert.match(detTxt,/本场动态权重分配/);
  }
  await p.locator('#detail summary').first().click();
  assert.ok(await p.locator('#detail table').count()>=2);
  await p.locator('#detail summary').first().click();
  await p.click('#seeTrack');
  await p.waitForSelector('#futureStats table');
  await p.waitForSelector('#score table');
  const trackText=await p.innerText('#futureStats');
  assert.match(trackText,/首次判断跟踪/);
  assert.match(trackText,/五年多源动态权重寻优/);
  assert.match(trackText,/8123/);
  assert.match(trackText,/13 \/ 16/);
  assert.match(trackText,/4 \/ 7/);
  await p.evaluate(()=>window.scrollTo(0,0));
  await p.waitForTimeout(250);
  await shot('track');
  assert.match(await p.innerText('#score'),/62 \/ 108/);
  await p.selectOption('#slot','T60');
  assert.match(await p.innerText('#score'),/16 \/ 108/);
  await p.selectOption('#group','COMMON'); await p.selectOption('#pool','NET');
  console.log((await p.innerText('#score')).slice(0,240));
  await tab('calculator');
  const lastInfo=p.locator('#matchCardsList [data-info]').last();
  if(await lastInfo.count()){
   await lastInfo.click();
   await p.waitForSelector('#tab-plans.active');
   assert.notEqual(await p.locator('#day').inputValue(),'');
   assert.ok(await p.locator('#daily .daily-title').count()===1);
   await tab('calculator');
  }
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
  await p.selectOption('#day',dayOpts[0]);
  await p.evaluate(()=>window.scrollTo(0,0));
  const check=async(width)=>{
   for(const name of ['plans','calculator','ledger','backtest','settings','personal']){
    await tab(name);
    const actual=await p.evaluate(()=>document.documentElement.scrollWidth);
    assert.doesNotMatch(await p.innerText('body'),/undefined|NaN/);
    console.log(name,actual);
    if(actual>width)errors.push(name+' overflow '+actual);
   }
   await tab('plans');
  };
  await check(1366);
  await p.setViewportSize({width:390,height:844});
  await p.waitForTimeout(250);await shot('mobile');
  await check(390);
  const risk=p.locator('.trap-strip button').first();
  if(await risk.count()){
   const mid=await risk.getAttribute('data-focus');
   await risk.click();
   assert.equal(await p.locator('.fixture[aria-pressed=true]').getAttribute('data-id'),mid);
   assert.doesNotMatch(await p.innerText('#detail'),/undefined|NaN/);
   assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=390));
   const line=p.locator('.line-view');
   if(await line.count()){
    await line.scrollIntoViewIfNeeded();
    await shot('mobile-line');
   }
  }
  console.log('errors',errors);
  assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
