import type { Page } from '@playwright/test';

/**
 * A fake phone for Ranyar's page (ADR 0549). It answers each
 * /api/satellite/<kind>/<name> request with `views[name]` (`{}` when absent),
 * or with what `views[name](body)` returns when it is a function,
 * keeps the change/* bodies in `writes`, and puts every request for a laptop's
 * /api in `laptop`, which the phone page never makes: a desktop component that
 * falls through the data seam shows up there, so end a test with
 * `expect(phone.laptop).toEqual([])`. `views` may be changed during a test.
 */
export async function fakePhone(page: Page, views: Record<string, unknown>) {
  const laptop: string[] = [];
  const writes: [string, unknown][] = [];
  const asked: string[] = [];
  page.on('request', request => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith('/api/') && !path.startsWith('/api/satellite/')) laptop.push(path);
  });
  await page.route('**/api/**', async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (!path.startsWith('/api/satellite/')) {
      await route.abort();
      throw new Error(`The phone page asked a laptop's ${path}: a desktop component fell through the data seam (ADR 0549).`);
    }
    const name = path.split('/').pop()!;
    asked.push(path.slice('/api/satellite/'.length));
    if (path.includes('/change/')) writes.push([name, request.postDataJSON()]);
    const view = views[name];
    await route.fulfill({ json: (typeof view === 'function' ? view(request.postDataJSON() ?? {}) : view) ?? {} });
  });
  return { laptop, writes, asked };
}
