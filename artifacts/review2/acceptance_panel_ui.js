const { chromium } = require(require('path').join(__dirname, '..', '..', '_e2e', 'pw', 'node_modules', 'playwright-core'));
(async()=>{
 const url=process.argv[2]; const project=process.argv[3];
 const b=await chromium.launch({channel:'msedge',headless:true});
 const c=await b.newContext({viewport:{width:1440,height:1000},locale:'en-US'});
 const p=await c.newPage(); const errors=[]; p.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
 await p.goto(url,{waitUntil:'networkidle',timeout:60000}); await p.waitForTimeout(2000);
 await p.selectOption('#project',project); await p.waitForTimeout(1800);
 const text=await p.locator('body').innerText();
 await p.screenshot({path:'artifacts/review2/acceptance-local-panel-mismatch.png',fullPage:true});
 console.log(JSON.stringify({notice:/Session binding needs attention/.test(text),expected:/Expected:/.test(text),actual:/Actual:/.test(text),guidance:/Select the project workspace/.test(text),errors},null,2));
 await b.close();
})().catch(e=>{console.error(e.stack||e);process.exit(1)});
