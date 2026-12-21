// Thumbnails for the T-crd1q Artifacts prototypes (src/app/proto/artifacts), from the invented
// contents in public/proto-artifacts, with `next dev -p 3427` running. The font is copied
// beside them first: cp src/app/fonts/Inter-Variable.ttf public/proto-artifacts/inter.ttf
// Usage: node scripts/artifact-prototype-assets.mjs
import { chromium } from 'playwright';
const base = 'http://localhost:3427/proto-artifacts/';
// Artifact id: the page its thumbnail shows. 16:10, as the dashboard's cards are.
const thumbs = {
  'A-r7k2m': 'deck-roadmap.html#1',
  'A-c4n8p': 'canvas-board.html',
  'A-p2q9w': 'pricing.html',
  'A-d6t3h': 'incident.html',
  'A-g5v1x': 'diagram.html',
  'A-i8z4c': 'icons.html',
  'A-w3e7r': 'metrics.html',
};
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 0.75 });
for (const [id, path] of Object.entries(thumbs)) {
  await page.goto(base + path, { waitUntil: 'networkidle' });
  await page.waitForTimeout(300);
  const file = `public/proto-artifacts/thumbs/${id}.png`;
  await page.screenshot({ path: file });
  console.log(file);
}
await browser.close();
