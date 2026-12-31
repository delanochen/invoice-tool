const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {chromium}=require('playwright');
const root=path.resolve(__dirname,'..');
const read=f=>fs.readFileSync(path.join(root,f),'utf8');
const output=path.join(root,'.visual-check','release-0710');
fs.mkdirSync(output,{recursive:true});
const picture='data:image/svg+xml;base64,'+Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" width="1800" height="1200"><rect width="1800" height="1200" fill="#1e4262"/><rect x="50" y="50" width="1700" height="1100" rx="30" fill="#d3dfdf"/><text x="900" y="600" font-size="110" text-anchor="middle" fill="#193b42">Test device</text></svg>').toString('base64');
test('shared image dialog: fit, zoom, original, return and responsive toolbar', {timeout:60000}, async()=>{
 const browser=await chromium.launch({headless:true,...(process.env.ERP_BUTTON_BROWSER?{channel:process.env.ERP_BUTTON_BROWSER}:{})});
 try{
  for(const [w,h] of [[1440,900],[390,844],[844,390]]){
   const page=await browser.newPage({viewport:{width:w,height:h}});
   const errors=[]; page.on('pageerror',e=>errors.push(e.message));
   await page.setContent('<a href="'+picture+'" data-image-preview>Test photo</a>'+read('templates/image_attachment_preview.html'));
   for(const f of ['static/design-tokens.css','static/styles.css','static/erp-buttons.css','static/attachment-preview.css'])await page.addStyleTag({content:read(f)});
   await page.addScriptTag({content:read('static/attachment-preview.js')});
   await page.locator('a').click(); await page.waitForFunction(()=>document.querySelector('#imageAttachmentPreviewImage').naturalWidth===1800);
   const d=page.locator('dialog'); const image=page.locator('#imageAttachmentPreviewImage');
   await page.waitForFunction(()=>document.querySelector('img').width<=document.querySelector('.photo-viewer-stage').clientWidth);
   const fit=await image.evaluate(e=>e.width);
   await page.screenshot({path:path.join(output,'preview-'+w+'.png')});
   await page.locator('[data-image-preview-in]').click(); assert.ok(await image.evaluate(e=>e.width)>fit);
   await page.locator('[data-image-preview-original]').click();assert.equal(await image.evaluate(e=>e.width),1800);
   await page.locator('[data-image-preview-fit]').click();assert.ok(await image.evaluate(e=>e.width)<=fit+1);
   await page.locator('[data-image-preview-close]').click();assert.equal(await d.evaluate(e=>e.open),false);
   assert.equal(await page.evaluate(src=>window.openAttachmentImagePreview(src,'API photo'),picture),true);
   await page.locator('[data-image-preview-close]').click(); assert.deepEqual(errors,[]);
   await page.close();
  }
 }finally{await browser.close();}
});
test('site selection filters and sorts while retaining selected site and details', {timeout:30000},async()=>{
 const browser=await chromium.launch({headless:true,...(process.env.ERP_BUTTON_BROWSER?{channel:process.env.ERP_BUTTON_BROWSER}:{})});
 try{
  const p=await browser.newPage({viewport:{width:390,height:844}});
  await p.setContent('<div id="buyerFilters" hidden><input id="buyerSearch"><select id="buyerSort"><option value="number">编号</option><option value="name">名称</option></select></div><select id="buyerSelect"><option value="" data-empty="无结果">请选择</option><option value="10" data-number="S10" data-name="Alpha" data-address="Austin" data-owner="Owner A" data-contact="Joe">S10 Alpha Owner A</option><option value="2" data-number="S2" data-name="Beta" data-address="Houston" data-owner="Owner B" data-contact="Amy">S2 Beta Owner B</option></select>'+['siteAddress','buyerContact','buyerContactDetails','buyerEmail','buyerOwner','buyerSize','buyerCountry','buyerManufacturer'].map(id=>'<input id="'+id+'">').join(''));
  await p.addScriptTag({content:read('static/service-order-form.js')});
  assert.deepEqual(await p.locator('#buyerSelect option').evaluateAll(a=>a.map(e=>e.value)),['','2','10']);
  await p.locator('#buyerSearch').fill('austin');assert.deepEqual(await p.locator('#buyerSelect option').evaluateAll(a=>a.map(e=>e.value)),['','10']);
  await p.locator('#buyerSelect').selectOption('10');assert.equal(await p.locator('#buyerContact').inputValue(),'Joe');
  await p.locator('#buyerSearch').fill('houston');assert.equal(await p.locator('#buyerSelect').inputValue(),'10');
  await p.locator('#buyerSearch').fill('');await p.locator('#buyerSort').selectOption('name');assert.deepEqual(await p.locator('#buyerSelect option').evaluateAll(a=>a.map(e=>e.value)),['','10','2']);
 }finally{await browser.close();}
});