const { chromium } = require(require('path').join(__dirname, '..', '..', '_e2e', 'pw', 'node_modules', 'playwright-core'));
(async()=>{
 const port=process.argv[2], token=process.argv[3];
 const b=await chromium.launch({channel:'msedge',headless:true});
 const c=await b.newContext({viewport:{width:1440,height:900},locale:'fa-IR'});
 const p=await c.newPage(); const errors=[]; p.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
 await p.goto(`http://127.0.0.1:${port}/live?token=${encodeURIComponent(token)}`,{waitUntil:'domcontentloaded'});
 await p.waitForTimeout(2500);
 const text=await p.locator('#project-body').innerText();
 await p.screenshot({path:'artifacts/review2/panel-ui-queue.png',fullPage:true});
 console.log(JSON.stringify({ok:text.includes('در صف')&&text.includes('2'),text,errors},null,2));
 await c.close(); await b.close();
})().catch(e=>{console.error(e.stack||e);process.exit(1)});
