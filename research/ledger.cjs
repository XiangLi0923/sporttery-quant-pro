const {chromium}=require('../match-replay/ui-check/node_modules/playwright-core');
const assert=require('node:assert/strict');
(async()=>{
 const b=await chromium.launch({channel:'msedge',headless:true});
 try{
 const p=await b.newPage();
 const errors=[];p.on('pageerror',e=>errors.push(e.message));
 p.setDefaultTimeout(6000);
 const url='http://127.0.0.1:'+process.argv[2];
 await p.goto(url);
 await p.click('#mainNav [data-tab="backoffice"]');
 await p.click('#backofficeNav [data-tab="personal"]');
 await p.waitForSelector('#balances .empty');
 const field=name=>p.locator('#entry [name="'+name+'"]');
 let n=0;
 async function record(id,kind,amount,ref=''){
  await field('id').fill(id);await field('kind').selectOption({label:kind});
  await field('amount').fill(amount);await field('ref').fill(ref);
  await p.click('#addEntry');
  await p.waitForFunction(n=>document.querySelectorAll('#journal tbody tr').length===n,++n);
 }
 await record('O','期初','100');await record('X','支出','10.20');
 await record('P','部分返还','1.03','X');await record('S','结算','0','X');
 assert.match(await p.innerText('#balances'),/90.83/);
 await record('R','冲正','0','S');await record('Z','结算','2.00','X');
 assert.match(await p.innerText('#balances'),/92.83/);
 assert.match(await p.innerText('#journal'),/已冲正/);
 const data=await p.request.get(url+'/api/personal/export?mode=backup');
 await p.setInputFiles('#restore',{name:'backup.csv',mimeType:'text/csv',buffer:await data.body()});
 await p.click('#import');
 await p.waitForFunction(()=>document.querySelector('#toast').textContent.includes('新增 0 条'));
 assert.equal(await p.locator('#journal tbody tr').count(),6);
 await p.click('#backofficeNav [data-tab=ledger]');await p.waitForSelector('#ticketsList .loading-box');
 assert.deepEqual(errors,[]);console.log('ledger UI: 6 entries, balance 92.83, reimport +0, simulation empty');
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
