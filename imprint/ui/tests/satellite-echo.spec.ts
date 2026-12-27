import { expect, test, type Page } from '@playwright/test';
import { spoken } from './satellite-fixtures';

// Echo over other apps (ADR 0652): the page Ranyar shows in Android's assistant window. The test plays EchoSession.kt.

const PLACES = ['card', 'stage', 'beside'] as const;
const LONG = 'Two are working. A third one waits for you: may it delete the old export folder? It asked twenty minutes ago.';

async function open(page: Page, place: string, reply?: (message: string) => string, last: object | null = null) {
  const requests: string[] = [];
  page.on('request', request => { if (new URL(request.url()).pathname.startsWith('/api')) requests.push(request.url()); });
  const echo = spoken(page, { token: 't1', place, last }, reply);
  await page.goto('/satellite/echo/');
  const over = page.locator(`.echo-over[data-place=${place}]`);
  await expect(over).toBeVisible();
  const line = (number: number, event: object | null, error: string | null = null) => page.evaluate(detail => {
    window.dispatchEvent(new CustomEvent('ranyar-answer', { detail }));
  }, event ? { number, line: JSON.stringify(event) } : { number, done: true, error });
  return { ...echo, over, line, requests };
}

for (const place of PLACES) for (const [width, height] of [[360, 740], [740, 360], [1205, 753]]) {
  test(`${place} shows and reads an answer while it is written, at ${width}x${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    const echo = await open(page, place);
    await expect(echo.over.getByRole('status')).toHaveText('Listening');
    await echo.tell({ words: 'What are my' });
    await expect(echo.over).toContainText('What are my');
    const first = await echo.ask('What are my agents doing?');
    expect(echo.asked).toContain(`echo-ask {"number":${first},"question":"What are my agents doing?"}`);
    await expect(echo.over.getByLabel('Echo is thinking')).toBeVisible();
    await echo.line(first, { type: 'source', device: 'Workshop' });
    await echo.line(first, { type: 'token', text: '**Two** are working. A third' });
    await expect.poll(() => echo.answer(first)).toBe('Two are working.');
    await echo.line(first, { type: 'token', text: LONG.slice('Two are working. A third'.length) });
    await echo.line(first, null);
    await echo.tell({ state: 'speaking' });
    await expect(echo.over).toContainText(LONG);
    expect(echo.said.at(-1)!.last).toBe(true);
    await expect(echo.over.getByRole('button', { name: 'Stop Echo' })).toBeVisible();
    // It has risen: only the moving dots and bars go on for ever.
    await echo.over.evaluate(over => Promise.all(over.getAnimations({ subtree: true })
      .filter(a => a.effect!.getComputedTiming().endTime !== Infinity).map(a => a.finished)));
    // All of it is on screen but the avatar's empty corners, and every control is large enough to touch.
    for (const part of [echo.over.getByRole('button', { name: 'Close Echo' }), echo.over.getByText('ago.', { exact: false }), echo.over.locator('.avatar')]) {
      const box = (await part.boundingBox())!;
      expect(box.x).toBeGreaterThanOrEqual(-8);
      expect(box.x + box.width).toBeLessThanOrEqual(width);
      expect(box.y + box.height).toBeLessThanOrEqual(height + 1);
    }
    for (const button of await echo.over.getByRole('button').all()) expect((await button.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    expect(echo.requests).toEqual([]);  // It has no server: Ranyar asks for it.
  });
}

for (const place of PLACES) test(`${place} goes on with what the window before was about`, async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  const echo = await open(page, place, undefined, { you: 'What are my agents doing?', echo: '**Two** are working.' });
  await expect(echo.over.getByRole('status')).toHaveText('Listening');
  await expect(echo.over.getByText('What are my agents doing?')).toBeVisible();
  await expect(echo.over.getByText('Two are working.')).toBeVisible();
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/goes-on-${place}.png`, omitBackground: true });
  // Read aloud when it was said, so it is only shown now.
  expect(echo.said).toEqual([]);
  const next = await echo.ask('Which ones?');
  await echo.line(next, { type: 'token', text: 'The gate and the forge.' });
  await echo.line(next, null);
  await expect(echo.over.getByText('The gate and the forge.')).toBeVisible();
  // Beside keeps the question before in sight, as between any two; the others show one at a time.
  await expect(echo.over.getByText('Two are working.')).toHaveCount(place === 'beside' ? 1 : 0);
});

test('what Ranyar did already is shown and said, and asks nobody', async ({ page }) => {
  const echo = await open(page, 'card');
  const number = await echo.ask('Turn off the hallway lights', 'The hallway lights are off.');
  await expect(echo.over).toContainText('The hallway lights are off.');
  expect(echo.answer(number)).toBe('The hallway lights are off.');
  expect(echo.asked.filter(a => a.startsWith('echo-ask'))).toEqual([]);
});

test('a question that needs the PIN keeps its place and is answered after it', async ({ page }) => {
  let locked = true;
  const echo = await open(page, 'card', message => message === 'echo-ask' && locked ? 'locked' : '');
  const first = await echo.ask('What are my agents doing?');
  await expect(echo.over).toContainText('That needs your PIN. Lights, heating and timers work without it.');
  expect(echo.answer(first)).toContain('That needs your PIN.');
  await echo.tell({ state: 'resting' });
  await page.waitForTimeout(300);
  expect(echo.asked).not.toContain('echo-close ');
  await echo.over.getByRole('button', { name: 'Enter PIN' }).click();
  expect(echo.asked).toContain('echo-unlock ');
  locked = false;
  const again = await echo.ask('What are my agents doing?');
  await echo.line(again, { type: 'token', text: 'Two are working.' });
  await echo.line(again, null);
  await expect(echo.over.getByText('Two are working.')).toBeVisible();
  await expect(echo.over.getByRole('button', { name: 'Enter PIN' })).toHaveCount(0);
  await expect(echo.over.getByText('That needs your PIN', { exact: false })).toHaveCount(0);
});

test('speaking or tapping stops an answer, and what still comes of it is left out', async ({ page }) => {
  const echo = await open(page, 'beside');
  const first = await echo.ask('What are my agents doing?');
  await echo.line(first, { type: 'token', text: 'Two are working. ' });
  await echo.tell({ state: 'speaking' });
  await echo.over.getByRole('button', { name: 'Stop Echo' }).click();
  expect(echo.asked).toContain('talk tap');
  await echo.tell({ state: 'interrupted' });
  expect(echo.asked).toContain('echo-stop ');
  await echo.line(first, { type: 'token', text: 'Too late.' });
  await echo.line(first, null);
  const second = await echo.ask('And the third?');
  await echo.line(second, { type: 'error', error: 'No laptop answers now.' });
  await expect(echo.over).toContainText('No laptop answers now.');
  await expect(echo.over).not.toContainText('Too late.');
  expect(echo.answer(second)).toBe('No laptop answers now.');
});

test('beside an app, Echo tells Android exactly what it covers', async ({ page }) => {
  await page.setViewportSize({ width: 1205, height: 753 });
  const echo = await open(page, 'beside');
  const areas = () => JSON.parse(echo.asked.filter(a => a.startsWith('echo-area')).at(-1)!.slice('echo-area '.length)) as number[][];
  await expect.poll(() => areas().length).toBe(1);
  await echo.ask('Turn off the hallway lights', 'The hallway lights are off.');
  await expect.poll(() => areas().length).toBe(3);
  // The corner once it has risen, then the two bubbles; the app's middle stays free.
  await expect.poll(async () => {
    const corner = (await echo.over.locator('.corner').boundingBox())!;
    return areas().some(([left, top]) => Math.abs(left - corner.x) <= 1 && Math.abs(top - corner.y) <= 1);
  }).toBe(true);
  expect(areas().every(([left, top, right, bottom]) => !(left < 500 && right > 500 && top < 300 && bottom > 300))).toBe(true);
});

test('Echo leaves when nobody speaks, when it is closed, and when the person taps beside it', async ({ page }) => {
  for (const [place, leave] of [
    ['card', echo => echo.tell({ state: 'resting' })],
    ['stage', echo => echo.over.getByRole('button', { name: 'Close Echo' }).click()],
    ['card', () => page.mouse.click(5, 5)],
    ['beside', echo => echo.tell({ ended: true, error: null })],
  ] as [string, (echo: Awaited<ReturnType<typeof open>>) => Promise<unknown>][]) {
    const echo = await open(page, place);
    await leave(echo);
    await expect.poll(() => echo.asked).toContain('echo-close ');
    page.removeAllListeners('dialog');
  }
});

test('Echo says why it cannot listen', async ({ page }) => {
  const asked: string[] = [];
  page.on('dialog', async dialog => {
    asked.push(dialog.message());
    await dialog.accept(dialog.message() === 'talk' ? '{"error":"Stop the recording before you talk to Echo."}' : '');
  });
  await page.goto('/satellite/echo/');
  await expect(page.locator('.echo-over').getByRole('alert')).toHaveText('Stop the recording before you talk to Echo.');
  expect(asked).not.toContain('echo-close');
});
