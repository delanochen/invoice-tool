const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const http=require('node:http');
const {chromium}=require('playwright');
const root=path.resolve(__dirname,'..');

test('root management worker and field offline cache have separate scopes and no account HTML', {timeout:60000}, async()=>{
  const server=http.createServer((req,res)=>{
    const pathname=new URL(req.url,'http://localhost').pathname;
    if (pathname==='/sw.js' || pathname==='/field/sw.js') {
      res.writeHead(200,{'Content-Type':'application/javascript','Cache-Control':'no-cache','Service-Worker-Allowed':pathname==='/sw.js'?'/':'/field/'});
      return res.end(fs.readFileSync(path.join(root,'static',pathname==='/sw.js'?'app-sw.js':'field-sw.js')));
    }
    if(pathname.startsWith('/static/')){
      const file=path.join(root,pathname.slice(1));
      if(!fs.existsSync(file)){res.writeHead(404);return res.end();}
      res.writeHead(200);return res.end(fs.readFileSync(file));
    }
    res.writeHead(200,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store'});
    res.end('<html><body>'+ (pathname==='/field/' ? (req.headers.cookie ? 'PRIVATE OPERATOR' : 'PUBLIC FIELD SHELL') : 'MANAGEMENT LIVE')+'</body></html>');
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const browser=await chromium.launch({headless:true,...(process.env.ERP_BUTTON_BROWSER?{channel:process.env.ERP_BUTTON_BROWSER}:{})});
  try{
    const base='http://127.0.0.1:'+server.address().port;
    const context=await browser.newContext();
    await context.addCookies([{name:'session', value:'fake-local-test',url:base}]);
    const page=await context.newPage();
    await page.goto(base+'/workspace');
    await page.evaluate(()=>navigator.serviceWorker.register('/sw.js',{scope:'/',updateViaCache:'none'}));
    await page.waitForFunction(async()=>Boolean((await navigator.serviceWorker.getRegistration('/workspace'))?.active));
    await page.goto(base+'/field/');
    assert.match(await page.locator('body').textContent(),/PRIVATE OPERATOR/);
    await page.evaluate(()=>navigator.serviceWorker.register('/field/sw.js',{scope:'/field/',updateViaCache:'none'}));
    await page.waitForFunction(async()=>Boolean((await navigator.serviceWorker.getRegistration('/field/'))?.active?.scriptURL.endsWith('/field/sw.js')));
    await page.reload();
    await page.waitForFunction(()=>navigator.serviceWorker.controller?.scriptURL.endsWith('/field/sw.js'));
    const shell=await page.evaluate(async()=>await (await caches.match('/field/')).text());
    assert.match(shell,/PUBLIC FIELD SHELL/);
    assert.doesNotMatch(shell,/PRIVATE OPERATOR/);
    await context.setOffline(true);
    await page.reload();
    assert.match(await page.locator('body').textContent(),/PUBLIC FIELD SHELL/);
    await context.setOffline(false);
    await page.goto(base+'/workspace');
    await page.waitForFunction(()=>navigator.serviceWorker.controller?.scriptURL.endsWith('/sw.js')&&!navigator.serviceWorker.controller?.scriptURL.endsWith('/field/sw.js'));
    assert.match(await page.locator('body').textContent(),/MANAGEMENT LIVE/);
    assert.equal(await page.evaluate(async()=>Boolean(await caches.match('/workspace'))),false);
    await context.close();
  } finally {
    await browser.close();server.close();
  }
});
