// Screenshots of the T-f64vm tablet prototypes (src/app/proto), with `next dev -p 3417` running.
// Usage: OUT=<folder> node scripts/tablet-prototype-shots.mjs [filter, such as b-land]
import { chromium } from 'playwright';
const base = 'http://localhost:3417/proto/';
const out = (process.env.OUT || 'proto-shots') + '/';
const filter = process.argv[2] || '';
const devices = {
  land: { viewport: { width: 1500, height: 900 }, deviceScaleFactor: 4 / 3, hasTouch: true, isMobile: false },
  port: { viewport: { width: 900, height: 1500 }, deviceScaleFactor: 4 / 3, hasTouch: true, isMobile: false },
  phone: { viewport: { width: 412, height: 915 }, deviceScaleFactor: 2.625, hasTouch: true, isMobile: true },
};
const shots = [];
for (const l of ['a', 'b', 'c']) {
  for (const s of ['home', 'chat', 'agent', 'notes']) shots.push([l, 'land', s, '']);
  shots.push([l, 'port', 'home', l === 'b' ? '&drawer=1' : '']);
  shots.push([l, 'port', 'chat', '']);
  shots.push([l, 'phone', 'home', l === 'c' ? '' : '&drawer=1']);
  shots.push([l, 'phone', 'chat', '']);
}
const browser = await chromium.launch();
for (const [d, opts] of Object.entries(devices)) {
  const todo = shots.filter(([l, dev, s]) => dev === d && `${l}-${dev}-${s}`.includes(filter));
  if (!todo.length) continue;
  const context = await browser.newContext({ ...opts, colorScheme: 'light' });
  await context.route('**/api/**', (route) => route.fulfill({ status: 404, contentType: 'application/json', body: '{"error":"prototype"}' }));
  const page = await context.newPage();
  for (const [l, dev, s, extra] of todo) {
    await page.goto(`${base}?layout=${l}&screen=${s}${extra}`, { waitUntil: 'networkidle' });
    await page.addStyleTag({ content: 'nextjs-portal{display:none!important}' });
    await page.waitForTimeout(400);
    const file = `${out}${l}-${dev}-${s}.png`;
    await page.screenshot({ path: file });
    console.log(file);
  }
  await context.close();
}
await browser.close();
