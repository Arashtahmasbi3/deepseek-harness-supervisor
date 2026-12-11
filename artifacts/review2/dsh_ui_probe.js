const { chromium } = require(require('path').join(__dirname, '..', '..', '_e2e', 'pw', 'node_modules', 'playwright-core'));
(async()=>{
 const url = process.argv[2];
 const b = await chromium.launch({channel:'msedge', headless:true});
 const c = await b.newContext({viewport:{width:1440,height:1000}, locale:'en-US'});
 const p = await c.newPage();
 const errors=[]; p.on('console',m=>{if(m.type()==='error') errors.push(m.text())});
 await p.goto(url, {waitUntil:'networkidle', timeout:60000});
 await p.waitForTimeout(3000);
 const text = (await p.locator('body').innerText()).slice(0,8000);
 const inputs = await p.locator('textarea,input,button,[contenteditable="true"]').evaluateAll(els => els.map(e => ({tag:e.tagName, type:e.type||'', placeholder:e.getAttribute('placeholder')||'', aria:e.getAttribute('aria-label')||'', text:(e.innerText||'').slice(0,80)})));
 await p.screenshot({path:'artifacts/review2/dsh-web-initial.png', fullPage:true});
 console.log(JSON.stringify({url,title:await p.title(),text,inputs,errors},null,2));
 await b.close();
})().catch(e=>{console.error(e.stack||e);process.exit(1)});
