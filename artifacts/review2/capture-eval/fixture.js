const { chromium } = require(require('path').join(__dirname, '..', '..', '_e2e', 'pw', 'node_modules', 'playwright-core'));
const fs = require('fs');
(async()=>{
 const url=process.argv[2];
 const b=await chromium.launch({channel:'msedge',headless:true});
 const c=await b.newContext({viewport:{width:1440,height:1000},locale:'en-US'});
 const p=await c.newPage();
 await p.goto(url,{waitUntil:'networkidle',timeout:60000});
 await p.waitForTimeout(5000);
 let body='';
 for(let i=0;i<20;i++){
   body=await p.locator('body').innerText();
   if(body.includes('Ran 4 tests') && body.includes('OK')) break;
   await p.waitForTimeout(2000);
 }
 fs.writeFileSync('artifacts/review2/local-eval/capture-fixture-body.txt',body,{encoding:'utf8'});
 console.log(JSON.stringify({chars:body.length,hasTestCommand:body.includes('python -m unittest discover -v'),hasResult:body.includes('Ran 4 tests'),hasOK:body.includes('OK')},null,2));
 await p.screenshot({path:'artifacts/review2/local-eval/capture-fixture.png',fullPage:true});
 await b.close();
})().catch(e=>{console.error(e.stack||e);process.exit(1)});
