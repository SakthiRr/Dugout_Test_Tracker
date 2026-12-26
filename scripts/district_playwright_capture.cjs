const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const browser = await chromium.launch({headless:true});
  const context = await browser.newContext({
    userAgent: 'Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 Chrome/131.0.0.0 Mobile Safari/537.36'
  });
  const page = await context.newPage();
  const out = fs.createWriteStream('lab-output/playwright/network.jsonl');
  page.on('request', r => out.write(JSON.stringify({kind:'request',url:r.url(),method:r.method(),resourceType:r.resourceType()})+'\n'));
  page.on('response', async r => {
    let bodyBytes = null, contentType = r.headers()['content-type'] || '';
    try { const b = await r.body(); bodyBytes = b.length; } catch {}
    out.write(JSON.stringify({kind:'response',url:r.url(),status:r.status(),contentType,bodyBytes})+'\n');
  });
  let result = {};
  try {
    const response = await page.goto(process.env.MOVIE_URL,{waitUntil:'domcontentloaded',timeout:60000});
    await page.waitForTimeout(8000);
    result = {navigation_status:response ? response.status() : null, final_url:page.url()};
    fs.writeFileSync('lab-output/playwright/page.html',await page.content());
  } catch (e) {
    result = {navigation_error:String(e)};
    try { fs.writeFileSync('lab-output/playwright/page.html',await page.content()); } catch {}
  }
  fs.writeFileSync('lab-output/playwright/navigation.json',JSON.stringify(result,null,2));
  out.end();
  await browser.close();
})();
