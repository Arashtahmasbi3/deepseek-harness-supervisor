const { chromium } = require(require('path').join(__dirname, '..', '..', '_e2e', 'pw', 'node_modules', 'playwright-core'));
(async()=>{
 const url = process.argv[2];
 const prompt = process.argv[3] || 'Create ui-goal.txt containing exactly UI-GOAL. Do not modify any other file.';
 const b = await chromium.launch({channel:'msedge', headless:true});
 const c = await b.newContext({viewport:{width:1440,height:1000}, locale:'en-US'});
 const p = await c.newPage();
 const errors=[]; p.on('console',m=>{if(m.type()==='error') errors.push(m.text())});
 await p.goto(url,{waitUntil:'networkidle',timeout:60000});
 await p.waitForTimeout(2500);
 const editor = p.locator('[contenteditable="true"]').first();
 await editor.click();
 await p.keyboard.type(prompt);
 await p.waitForTimeout(500);
 await p.getByRole('button',{name:'Send message'}).click();
 await p.waitForTimeout(1500);
 // Wait for the turn to finish (send button returns / no stop control).
 for (let i=0;i<60;i++) {
   await p.waitForTimeout(2000);
   const body = await p.locator('body').innerText();
   if (/ui-goal|UI-GOAL|Created|created|done|Done/i.test(body) && !/Stop|Cancel/i.test(body)) break;
 }
 const body = (await p.locator('body').innerText()).slice(0,12000);
 await p.screenshot({path:'artifacts/review2/dsh-web-goal.png',fullPage:true});
 const links = await p.locator('a').evaluateAll(els=>els.map(e=>({text:(e.innerText||'').slice(0,120),href:e.href})).filter(x=>x.href));
 console.log(JSON.stringify({url,page_url:p.url(),title:await p.title(),body,links,errors},null,2));
 await b.close();
})().catch(e=>{console.error(e.stack||e);process.exit(1)});
