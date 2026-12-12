const { chromium } = require(require('path').join(__dirname, '..', '..', '_e2e', 'pw', 'node_modules', 'playwright-core'));
const fs = require('fs');
(async()=>{
 const url=process.argv[2]; const errorFile=process.argv[3];
 const b=await chromium.launch({channel:'msedge',headless:true});
 const c=await b.newContext({viewport:{width:1440,height:1000},locale:'en-US'});
 const p=await c.newPage(); const errors=[]; p.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
 await p.goto(url,{waitUntil:'networkidle',timeout:60000}); await p.waitForTimeout(2000);
 await p.selectOption('#project','observer-dedicated'); await p.waitForTimeout(1800);
 const mismatchText=await p.locator('body').innerText();
 await p.screenshot({path:'artifacts/review2/panel-workspace-mismatch.png',fullPage:true});
 const mismatchOk=mismatchText.includes('Session binding needs attention') && mismatchText.includes('Expected:') && mismatchText.includes('Actual:') && mismatchText.includes('Select the project workspace');
 try{fs.rmSync(errorFile,{force:true});}catch(e){}
 await p.reload({waitUntil:'networkidle'}); await p.waitForTimeout(1500);
 await p.selectOption('#project','observer-dedicated'); await p.waitForTimeout(1800);
 const recoveryText=await p.locator('body').innerText();
 await p.screenshot({path:'artifacts/review2/panel-workspace-recovered.png',fullPage:true});
 const recoveryOk=!recoveryText.includes('Session binding needs attention');
 console.log(JSON.stringify({mismatchOk,recoveryOk,errors},null,2)); await b.close();
})().catch(e=>{console.error(e.stack||e);process.exit(1)});
