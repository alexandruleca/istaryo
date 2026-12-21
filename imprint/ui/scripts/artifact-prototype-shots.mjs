// Screenshots of the T-crd1q Artifacts prototypes (src/app/proto/artifacts), with `next dev -p 3427`
// running and the thumbnails made (scripts/artifact-prototype-assets.mjs). Thumbnail requests go to
// the invented PNGs in public/proto-artifacts/thumbs; every other API call answers 404.
// Usage: OUT=<folder> node scripts/artifact-prototype-shots.mjs [filter, such as b-land]
import { existsSync, readFileSync } from 'node:fs';
import { chromium } from 'playwright';
const base = 'http://localhost:3427/proto/artifacts/';
const out = (process.env.OUT || 'proto-shots') + '/';
const filter = process.argv[2] || '';
const devices = {
  land: { viewport: { width: 1500, height: 900 }, deviceScaleFactor: 4 / 3, hasTouch: true, isMobile: false },
  port: { viewport: { width: 900, height: 1500 }, deviceScaleFactor: 4 / 3, hasTouch: true, isMobile: false },
  phone: { viewport: { width: 412, height: 915 }, deviceScaleFactor: 2.625, hasTouch: true, isMobile: true },
};
const shots = [];
for (const l of ['a', 'b', 'c']) {
  for (const s of ['library', 'deck', 'canvas', 'page', 'versions', 'comments']) shots.push([l, 'land', s]);
  for (const d of ['port', 'phone']) for (const s of ['library', 'deck', 'comments']) shots.push([l, d, s]);
}
const browser = await chromium.launch();
for (const [d, opts] of Object.entries(devices)) {
  const todo = shots.filter(([l, dev, s]) => dev === d && `${l}-${dev}-${s}`.includes(filter));
  if (!todo.length) continue;
  const context = await browser.newContext({ ...opts, colorScheme: 'light' });
  await context.route('**/api/**', (route) => {
    const thumb = route.request().url().match(/\/api\/artifacts\/(A-[a-z0-9]+)\/versions\/[^/]+\/thumbnail/);
    const file = thumb && `public/proto-artifacts/thumbs/${thumb[1]}.png`;
    if (file && existsSync(file)) return route.fulfill({ status: 200, contentType: 'image/png', body: readFileSync(file) });
    return route.fulfill({ status: 404, contentType: 'application/json', body: '{"error":"prototype"}' });
  });
  const page = await context.newPage();
  for (const [l, dev, s] of todo) {
    await page.goto(`${base}?layout=${l}&screen=${s}`, { waitUntil: 'networkidle' });
    await page.addStyleTag({ content: 'nextjs-portal{display:none!important}' });
    await page.waitForTimeout(700);
    const file = `${out}${l}-${dev}-${s}.png`;
    await page.screenshot({ path: file });
    console.log(file);
  }
  await context.close();
}
await browser.close();
