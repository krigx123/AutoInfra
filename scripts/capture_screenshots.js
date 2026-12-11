// Capture full-page screenshots of every dashboard page.
// Usage: node scripts/capture_screenshots.js <baseUrl> <outDir>
// Requires Playwright (preinstalled in the dev container; elsewhere: npm i -g playwright).
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

// Streamlit scrolls inside its main container, so fullPage alone captures only the viewport.
// Grow the viewport to the content height (capped) before each capture.
async function fitViewport(page) {
  const h = await page.evaluate(() => {
    const el = document.querySelector('[data-testid="stMain"]') || document.querySelector('section.main');
    const inner = el && el.firstElementChild;
    return Math.max(el ? el.scrollHeight : 0, inner ? inner.scrollHeight : 0, 900);
  });
  await page.setViewportSize({ width: 1440, height: Math.min(h + 40, 7000) });
  await page.waitForTimeout(1500);
}

(async () => {
  const base = process.argv[2] || 'http://localhost:8501';
  const out = process.argv[3] || 'docs/screenshots';
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
  await page.goto(base, { waitUntil: 'networkidle' });
  await page.waitForSelector('[data-testid="stSidebarNav"]', { timeout: 60000 });
  const links = await page.$$eval('[data-testid="stSidebarNav"] a', as => as.map(a => ({ href: a.href, text: a.innerText.trim() })));
  console.log(JSON.stringify(links));
  let i = 0;
  for (const l of links) {
    i += 1;
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(l.href, { waitUntil: 'networkidle' });
    // wait for Streamlit to finish running the script
    await page.waitForTimeout(1500);
    for (let t = 0; t < 60; t++) {
      const running = await page.$('[data-testid="stStatusWidget"]');
      if (!running) break;
      await page.waitForTimeout(1000);
    }
    await page.waitForTimeout(2500);
    const slug = l.text.split('\n').filter(Boolean).pop().toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
    const file = path.join(out, `${String(i).padStart(2, '0')}_${slug}.png`);
    await fitViewport(page);
    await page.screenshot({ path: file, fullPage: true });
    console.log('saved', file);
    // Pages with a primary action (e.g. "Generate report") get a second capture after clicking it.
    const action = await page.$('button[kind="primary"]:has-text("Generate report")');
    if (action) {
      await action.click();
      await page.waitForTimeout(2000);
      for (let t = 0; t < 120; t++) {
        if (!(await page.$('[data-testid="stStatusWidget"]'))) break;
        await page.waitForTimeout(1000);
      }
      await page.waitForTimeout(3000);
      const file2 = file.replace(/\.png$/, '_generated.png');
      await fitViewport(page);
      await page.screenshot({ path: file2, fullPage: true });
      console.log('saved', file2);
    }
  }
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
