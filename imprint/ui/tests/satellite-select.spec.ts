import { expect, test, type Locator, type Page } from '@playwright/test';
import { expectTouchTargets, phoneBoard } from './satellite-fixtures';

// Selecting and copying from a conversation in the phone and tablet app (T-ejd1s): a long press selects a word and
// keeps it while the conversation goes on, a long press on a link offers what to do with it, and one tap copies a message.
test.use({ viewport: { width: 1000, height: 1200 }, hasTouch: true, permissions: ['clipboard-read', 'clipboard-write'] });

const now = Math.floor(Date.now() / 1000);
const agent = {
  id: 'a1', client: 'claude-code', name: 'Ada', project: 'harbor', workspace: 'team', state: 'working', title: 'Upload limits',
  directory: '/home/dev/harbor', model: 'claude-opus-5-5', started_at: now - 1800, last_seen: now - 5, task: null, dispatched: null,
  prompts: [], activity: { kind: 'thinking', label: 'Working', detail: '', since: now - 5, long: false },
};
const LINK = 'https://example.org/limits?from=chat';
const said = `The bucket holds **ten** uploads.\n\nRead [the limits page](${LINK}) before you change it.`;

type Entry = Record<string, unknown>;
const first: Entry[] = [
  { kind: 'prompt', id: '10:p', at: now - 1700, text: 'Add rate limiting to the endpoint.' },
  { kind: 'reply', id: '20:r', at: now - 1650, text: said },
];

/** The app open on a session whose trail grows with `write`, as its device's polls bring it. */
async function openSession(page: Page) {
  let next = 100;
  let waiting: Entry[] = [];
  await page.route('**/api/**', async route => {
    const name = new URL(route.request().url()).pathname.split('/').pop()!;
    const body = route.request().postDataJSON() ?? {};
    const trail = { client: 'claude', start: 0, size: 900, more_before: false, transcript: true, messages: [] };
    const answers: Record<string, unknown> = {
      status: { pairs: [{ name: 'Workstation', workspace: 'team', last: now, error: '', active: false }], pairing: {}, push: null },
      live: [{ name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'], start_workspaces: [], report: { agents: [agent] } }],
      history: [], needs: [], board: phoneBoard(), notes: { notes: [], total: 0 },
    };
    if (name === 'conversation') {
      const entries = body.after === undefined ? first : waiting;
      if (body.after !== undefined) waiting = [];
      return route.fulfill({ json: { ...trail, next: ++next, entries } });
    }
    await route.fulfill({ json: answers[name] ?? {} });
  });
  await page.goto('/satellite/#dashboard=unlock');
  await page.getByRole('navigation', { name: 'Pages' }).getByRole('button', { name: /^Agents/ }).click();
  await page.getByRole('region', { name: /^Running ·/ }).getByRole('button', { name: /Upload limits/ }).click();
  const log = page.getByRole('log', { name: 'Conversation with Ada' });
  await expect(log.getByText('The bucket holds')).toBeVisible();
  return { log, write: (...entries: Entry[]) => { waiting = entries; } };
}

/** The app open on Ask, with one reply whose words `write` sends one by one and `end` finishes. */
async function openAsk(page: Page) {
  await page.addInitScript(() => {
    const real = window.fetch;
    window.fetch = (input, init) => {
      if (!String(input).endsWith('/api/satellite/chat')) return real(input, init);
      const body = new ReadableStream({ start: control => { (window as unknown as { reply: unknown }).reply = control; } });
      return Promise.resolve(new Response(body));
    };
  });
  await page.route('**/api/**', async route => {
    const name = new URL(route.request().url()).pathname.split('/').pop()!;
    const answers: Record<string, unknown> = {
      status: { pairs: [{ name: 'Laptop', workspace: 'team' }], pairing: {} }, board: phoneBoard(), needs: [], live: [],
      home: { device: 'Laptop', cloud: null, keeps: true }, chats: { home: [], phone: [] },
    };
    await route.fulfill({ json: answers[name] ?? {} });
  });
  await page.goto('/satellite/#dashboard=unlock');
  await page.getByRole('button', { name: 'Ask', exact: true }).click();
  await page.getByLabel('Message', { exact: true }).fill('What is the limit?');
  await page.getByRole('button', { name: 'Send' }).click();
  type Control = ReadableStreamDefaultController<Uint8Array>;
  const reply = page.getByRole('article', { name: "Istaryo's reply" });
  return {
    reply,
    write: (text: string) => page.evaluate(line => {
      (window as unknown as { reply: Control }).reply.enqueue(new TextEncoder().encode(line + '\n'));
    }, JSON.stringify({ type: 'token', text })),
    end: () => page.evaluate(() => (window as unknown as { reply: Control }).reply.close()),
  };
}

/** A finger held on the middle of `word` in `where` until Android's long press, then lifted. */
async function longPress(page: Page, where: Locator, word: string) {
  const at = await where.evaluate((element, word) => {
    const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const start = node.textContent!.indexOf(word);
      if (start < 0) continue;
      const range = document.createRange();
      range.setStart(node, start);
      range.setEnd(node, start + word.length);
      const box = range.getBoundingClientRect();
      return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
    }
    throw Error(`No ${word} here`);
  }, word);
  // Chromium times a long press itself only for touches it makes from a held mouse; an injected touch ends as a tap.
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Emulation.setEmitTouchEventsForMouse', { enabled: true, configuration: 'mobile' });
  // It acknowledges none of these: a touch made from the mouse takes the mouse event's place.
  const mouse = (type: 'mousePressed' | 'mouseReleased') => void cdp.send('Input.dispatchMouseEvent',
    { type, ...at, button: 'left', buttons: type === 'mousePressed' ? 1 : 0, clickCount: 1 }).catch(() => {});
  mouse('mousePressed');
  await page.waitForTimeout(900);
  mouse('mouseReleased');
  await page.waitForTimeout(100);
  await cdp.send('Emulation.setEmitTouchEventsForMouse', { enabled: false });
  await cdp.detach();
}

const selected = (page: Page) => page.evaluate(() => document.getSelection()!.toString());
const letGo = (page: Page) => page.evaluate(() => document.getSelection()!.removeAllRanges());
const clipboard = (page: Page) => page.evaluate(() => navigator.clipboard.readText());
const WAITS = 'More was written. It shows once nothing here is selected.';

test('a word selected in a session stays selected while the agent writes on', async ({ page }) => {
  const { log, write } = await openSession(page);
  await longPress(page, log, 'bucket');
  expect(await selected(page)).toBe('bucket');
  write({ kind: 'reply', id: '30:r', at: now - 60, text: 'The tests pass.' });
  await expect(log.getByText('The tests pass.')).toBeVisible();
  expect(await selected(page)).toBe('bucket');
});

test('a session\'s reply holds its words while one is selected, but not when others take their place', async ({ page }) => {
  const { log, write } = await openSession(page);
  const reply = { kind: 'reply', id: '30:r', at: now - 60, open: true };
  write({ ...reply, text: 'The tests' });
  await expect(log.getByText('The tests')).toBeVisible();
  await longPress(page, log, 'tests');
  write({ ...reply, text: 'The tests pass.' });
  await expect(log.getByText(WAITS)).toBeVisible();
  expect(await selected(page)).toBe('tests');
  write({ ...reply, text: 'One test fails.' });
  await expect(log.getByText('One test fails.')).toBeVisible();
  await expect(log.getByText(WAITS)).toHaveCount(0);
});

test('a word selected in a reply being written stays selected, and the rest shows once it is let go', async ({ page }) => {
  const { reply, write, end } = await openAsk(page);
  await write('The bucket holds');
  await expect(reply.getByText('The bucket holds')).toBeVisible();
  await longPress(page, reply, 'bucket');
  expect(await selected(page)).toBe('bucket');
  await write(' ten uploads.');
  await write('\n\nEach device has its own.');
  // What was written meanwhile waits, and the reply says so.
  await expect(reply.getByText(WAITS)).toBeVisible();
  expect(await selected(page)).toBe('bucket');
  await letGo(page);
  await expect(reply.getByText('The bucket holds ten uploads.')).toBeVisible();
  await expect(reply.getByText('Each device has its own.')).toBeVisible();
  await expect(reply.getByText(WAITS)).toHaveCount(0);
  await end();
});

test('the page stays where it is while text is selected, and goes to the latest once it is let go', async ({ page }) => {
  const { log, write } = await openSession(page);
  const scroller = page.locator('#satellite-page');
  const fromEnd = () => scroller.evaluate(box => box.scrollHeight - box.scrollTop - box.clientHeight);
  write({ kind: 'reply', id: '30:r', at: now - 60, text: 'One line.\n\n'.repeat(60) + 'The tests pass.' });
  await expect(log.getByText('The tests pass.')).toBeInViewport();
  await longPress(page, log, 'tests');
  const at = await scroller.evaluate(box => box.scrollTop);
  write({ kind: 'reply', id: '40:r', at: now - 30, text: 'Another line.\n\n'.repeat(20) + 'It is ready to merge.' });
  await expect(log.getByText('It is ready to merge.')).toBeAttached();
  expect(await selected(page)).toBe('tests');
  expect(await scroller.evaluate(box => box.scrollTop)).toBe(at);
  await letGo(page);
  await expect(log.getByText('It is ready to merge.')).toBeInViewport();
  expect(await fromEnd()).toBeLessThan(2);
});

test('a long press on a link offers to open it, copy its address and share it', async ({ page }) => {
  const { log } = await openSession(page);
  const prompts: string[][] = [];
  page.on('dialog', async dialog => { prompts.push([dialog.message(), dialog.defaultValue()]); await dialog.accept(''); });
  // Open goes wherever a tap goes, which the page decides.
  await page.evaluate(() => document.addEventListener('click', event => {
    const link = event.target instanceof Element && event.target.closest('a[href]');
    if (link) { event.preventDefault(); document.body.dataset.tapped = link.getAttribute('href')!; }
  }, true));
  const menu = page.getByRole('menu');
  await longPress(page, log, 'the limits page');
  await expect(menu).toContainText(LINK);
  await expect(menu.getByRole('menuitem')).toHaveText(['Open link', 'Copy link', 'Share link']);
  await expectTouchTargets(menu);
  await expect(page.locator('body')).not.toHaveAttribute('data-tapped');

  await menu.getByRole('menuitem', { name: 'Copy link' }).tap();
  await expect(page.getByText('Link copied')).toBeVisible();
  expect(await clipboard(page)).toBe(LINK);
  await expect(menu).toHaveCount(0);

  await longPress(page, log, 'the limits page');
  await menu.getByRole('menuitem', { name: 'Share link' }).tap();
  await expect.poll(() => prompts).toEqual([['share-link', LINK]]);
  await expect(menu).toHaveCount(0);

  await longPress(page, log, 'the limits page');
  await menu.getByRole('menuitem', { name: 'Open link' }).tap();
  await expect(page.locator('body')).toHaveAttribute('data-tapped', LINK);
});

test('one tap copies a whole message in a session', async ({ page }) => {
  const { log } = await openSession(page);
  await log.getByRole('article', { name: 'Prompt' }).getByRole('button', { name: 'Copy message' }).tap();
  await expect.poll(() => clipboard(page)).toBe('Add rate limiting to the endpoint.');
  await log.getByRole('article', { name: 'Reply' }).getByRole('button', { name: 'Copy reply' }).tap();
  await expect.poll(() => clipboard(page)).toBe(said);
});

test('one tap copies a whole message in Ask', async ({ page }) => {
  const { reply, write, end } = await openAsk(page);
  await write('Ten uploads.');
  await end();
  await reply.getByRole('button', { name: 'Copy reply' }).tap();
  await expect.poll(() => clipboard(page)).toBe('Ten uploads.');
  await page.getByRole('button', { name: 'Copy message' }).tap();
  await expect.poll(() => clipboard(page)).toBe('What is the limit?');
});
