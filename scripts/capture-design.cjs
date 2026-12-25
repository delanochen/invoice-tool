const { mkdir } = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require('playwright');

async function main() {
  const [url, output, ready = process.env.DESIGN_READY_SELECTOR] = process.argv.slice(2);
  if (!url || !output || !ready) {
    throw new Error('Usage: node scripts/capture-design.cjs <url> <output-dir> <ready-selector>');
  }
  const sizes = (process.env.DESIGN_VIEWPORTS || '390x844,844x390,1440x900').split(',');
  if (sizes.some(size => !/^[1-9]\d*x[1-9]\d*$/.test(size))) {
    throw new Error('DESIGN_VIEWPORTS must contain comma-separated WIDTHxHEIGHT values.');
  }
  await mkdir(output, { recursive: true });
  const browser = await chromium.launch({ channel: process.env.DESIGN_BROWSER });
  try {
    for (const size of sizes) {
      const [width, height] = size.split('x').map(Number);
      const context = await browser.newContext({
        viewport: { width, height },
        storageState: process.env.DESIGN_STORAGE_STATE,
        reducedMotion: 'reduce',
      });
      try {
        const page = await context.newPage();
        const response = await page.goto(url, { waitUntil: 'load' });
        if (!response?.ok()) throw new Error('Page load failed: ' + response?.status());
        await page.locator(ready).first().waitFor({ state: 'visible' });
        await page.evaluate(() => document.fonts.ready);
        const filename = path.resolve(output, size + '.png');
        await page.screenshot({ path: filename, fullPage: true, animations: 'disabled' });
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
        console.log(size, page.url(), filename, 'horizontal overflow=' + Math.max(0, overflow) + 'px');
        if (overflow > 1) process.exitCode = 1;
      } finally {
        await context.close();
      }
    }
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
