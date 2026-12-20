import { expect, test, type Page } from '@playwright/test';

// The phone's Ask page and Note help, answered by a mocked loopback host (T-w8s8s).
test.use({ viewport: { width: 360, height: 740 } });

type Reply = unknown | ((body: Record<string, unknown>) => unknown);

async function phone(page: Page, replies: Record<string, Reply>, chat: string[][] = []) {
  const asked: [string, Record<string, unknown>][] = [];
  const data: Record<string, unknown> = {
    status: { pairs: [{ name: 'Laptop', workspace: 'team' }], pairing: {} }, board: [], needs: [], live: [],
    notes: { notes: [{ id: 'n1', heading: 'Trip', excerpt: 'Bring tickets' }], total: 1 },
    note: { id: 'n1', title: 'Trip', body: 'bring the tickets', revision: 2, summary: '', summary_current: false },
  };
  await page.route('**/api/**', async route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    expect(req.headers()['x-imprint-dashboard']).toBe('unlock');
    const body = req.postDataJSON() ?? {};
    if (path === '/api/satellite/chat') {
      asked.push(['chat', body]);
      const lines = chat.shift() ?? [];
      return route.fulfill({ contentType: 'application/x-ndjson', body: lines.map(l => l + '\n').join('') });
    }
    const op = path.split('/').pop()!;
    if (path.includes('/ask/')) {
      asked.push([op, body]);
      const reply = replies[op];
      return route.fulfill({ json: typeof reply === 'function' ? reply(body) : reply ?? null });
    }
    await route.fulfill({ json: data[op] ?? {} });
  });
  await page.goto('/satellite/#dashboard=unlock');
  await page.getByRole('button', { name: 'Ask', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Ask' })).toBeVisible();
  return asked;
}

const event = (value: object) => JSON.stringify(value);

test('chat streams the laptop reply and Echo speaks the answer to a spoken question', async ({ page }) => {
  const asked = await phone(page, { home: { device: 'Laptop', cloud: null } }, [
    [event({ type: 'source', device: 'Laptop' }), event({ type: 'status', text: 'Searching your memory…' }),
      event({ type: 'token', text: 'The launch ' }), event({ type: 'token', text: 'is **Friday**.' })],
    [event({ type: 'source', device: 'Laptop' }), event({ type: 'token', text: 'Pack the [tickets](https://x.org).' })],
  ]);
  await expect(page.getByText('Answers come from Laptop.')).toBeVisible();
  await page.getByLabel('Message', { exact: true }).fill('When is the launch?');
  await page.getByRole('button', { name: 'Send' }).click();
  // The reply is Markdown, as in desktop Chat (T-hh9tz).
  await expect(page.getByText('The launch is Friday.')).toBeVisible();
  await expect(page.getByRole('article', { name: "Istaryo's reply" }).getByText('Friday', { exact: true })).toHaveJSProperty('tagName', 'STRONG');
  await expect(page.getByText('From Laptop', { exact: true })).toBeVisible();

  const prompts: [string, string][] = [];
  page.on('dialog', async dialog => {
    prompts.push([dialog.message(), dialog.defaultValue()]);
    await dialog.accept(dialog.message() === 'listen' ? '{"text":"What should I pack?"}' : '');
  });
  await page.getByRole('button', { name: 'Talk' }).click();
  await expect(page.getByRole('link', { name: 'tickets' })).toHaveAttribute('href', 'https://x.org');
  await expect.poll(() => prompts.length).toBe(2);
  expect(prompts).toEqual([['listen', ''], ['speak', 'Pack the tickets.']]);
  expect(asked).toEqual([['home', {}], ['chat', { message: 'When is the launch?', history: [] }],
    ['chat', { message: 'What should I pack?', history: [
      { role: 'user', content: 'When is the launch?' }, { role: 'assistant', content: 'The launch is **Friday**.' }] }]]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360);
});

test('without a laptop the phone keeps a cloud key and shows a refusal', async ({ page }) => {
  let cloud: unknown = null;
  const asked = await phone(page, {
    home: () => ({ device: null, cloud }),
    'cloud-save': (body: Record<string, unknown>) => (cloud = { kind: body.kind, title: 'OpenAI', model: body.model, host: 'api.openai.com', key: true }),
  }, [[event({ type: 'source', cloud: 'OpenAI' }), event({ type: 'notice', text: 'No laptop is reachable: OpenAI answers without your memory.' }),
    event({ type: 'error', error: 'The provider refused the key. Check it in Chat without a laptop.' })]]);
  await expect(page.getByText('No laptop is reachable. Open Istaryo on your laptop, or add a cloud key below.')).toBeVisible();
  await page.getByText('Chat without a laptop').click();
  await page.getByLabel('Provider').selectOption('openai');
  await page.getByLabel('Model').fill('gpt-x');
  await expect(page.getByLabel('Key')).toHaveAttribute('type', 'password');
  await page.getByLabel('Key').fill('sk-fake');
  await page.getByRole('button', { name: 'Save connection' }).click();
  await expect(page.getByText('OpenAI · gpt-x · key saved')).toBeVisible();
  await expect(page.getByText('Chat uses OpenAI without your memory.')).toBeVisible();
  await page.getByLabel('Message', { exact: true }).fill('Hello');
  await page.getByRole('button', { name: 'Send' }).click();
  await expect(page.getByRole('alert').filter({ hasText: 'The reply failed' }))
    .toContainText('The provider refused the key. Check it in Chat without a laptop.');
  await expect(page.getByText('From OpenAI, without your memory')).toBeVisible();
  expect(asked.filter(([op]) => op === 'cloud-save')).toEqual([['cloud-save', { model: 'gpt-x', key: 'sk-fake', kind: 'openai' }]]);
});

test('search shows the laptop results, or the exact local matches and why', async ({ page }) => {
  let online = true;
  await phone(page, {
    home: { device: 'Laptop', cloud: null },
    search: (body: Record<string, unknown>) => online ? { source: 'home', device: 'Laptop', text: `[1] ${body.mode}: Heron` }
      : { source: 'local', reason: 'No paired laptop is reachable. Open Istaryo on your laptop and keep it online.',
        results: [{ kind: 'Note', id: 'n1', title: 'Trip', excerpt: 'Heron tickets' }] },
  });
  await page.getByRole('tab', { name: 'Search' }).click();
  await page.getByLabel('Search your memory').fill('heron');
  await page.getByRole('button', { name: 'Recall facts' }).click();
  await expect(page.getByText('[1] recall: Heron')).toBeVisible();
  online = false;
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await expect(page.locator('p[role=alert]')).toContainText('No paired laptop is reachable');
  await expect(page.getByText('Heron tickets')).toBeVisible();
});

test('shares list their state and a share can be sent from the page or again', async ({ page }) => {
  const first = { id: 's1', at: 1797700000, state: 'unconfirmed', error: 'Laptop did not answer in time', device: 'Laptop',
    kind: 'URL', preview: 'https://example.org/a' };
  let shared = [first];
  const asked = await phone(page, { home: { device: 'Laptop', cloud: null }, shares: () => shared, share: () => shared,
    'share-retry': () => (shared = [{ ...first, state: 'waiting', error: '' }]) });
  await page.getByRole('tab', { name: 'Shared' }).click();
  await expect(page.getByText('Laptop did not confirm it: Laptop did not answer in time. It may be stored already.')).toBeVisible();
  await page.getByLabel('URL or text').fill('Remember the blue door');
  await page.getByRole('button', { name: 'Send to memory' }).click();
  await page.getByRole('button', { name: 'Send again' }).click();
  await expect(page.getByText('Waiting for your laptop')).toBeVisible();
  expect(asked.find(([op]) => op.startsWith('share'))).toEqual(['shares', {}]);
  expect(asked.filter(([op]) => op === 'share' || op === 'share-retry')).toEqual([
    ['share', { text: 'Remember the blue door' }], ['share-retry', { id: 's1' }]]);
});

test('Title and Tidy fill the editor and Summarize keeps a summary of the saved Note', async ({ page }) => {
  const asked = await phone(page, { home: { device: 'Laptop', cloud: null }, assist: (body: Record<string, unknown>) =>
    ({ suggestion: { title: 'Tuesday train', tidy: 'Bring the tickets.', summarize: 'Tickets.' }[body.action as string], device: 'Laptop' }) });
  await page.getByRole('button', { name: 'Back' }).click();  // a phone's bottom bar stays out of an open chat
  await page.getByRole('button', { name: 'Notes' }).click();
  await page.getByText('Trip').click();
  await page.getByRole('button', { name: 'Title', exact: true }).click();
  await expect(page.getByLabel('Note title')).toHaveValue('Tuesday train');
  await page.getByRole('button', { name: 'Tidy', exact: true }).click();
  await expect(page.getByLabel('Note text')).toHaveValue('Bring the tickets.');
  await page.getByRole('button', { name: 'Summarize', exact: true }).click();
  await expect(page.getByText('Summary by Laptop')).toBeVisible();
  expect(asked.filter(([op]) => op === 'assist')).toEqual([
    ['assist', { action: 'title', text: 'bring the tickets' }], ['assist', { action: 'tidy', text: 'bring the tickets' }],
    ['assist', { action: 'summarize', id: 'n1' }]]);
});

// scroll="page" (T-hh9tz review): the page around the chat scrolls, each
// question follows to its answer, and Jump to latest brings back a reader who
// scrolled up.
test('the chat follows each question to its answer, and Jump to latest returns a reader who scrolled up', async ({ page }) => {
  const long = 'A long answer line that fills the phone screen. '.repeat(24);
  await phone(page, { home: { device: 'Laptop', cloud: null } },
    [1, 2, 3].map(i => [event({ type: 'source', device: 'Laptop' }), event({ type: 'token', text: `Answer ${i}. ${long}` })]));
  const box = page.getByLabel('Message', { exact: true });
  // The page's scroller: the nearest ancestor of the composer that scrolls.
  const scroller = (top?: number) => box.evaluate((el, to) => {
    let s = el.parentElement;
    while (s && !['auto', 'scroll'].includes(getComputedStyle(s).overflowY)) s = s.parentElement;
    if (!s) return -1;
    if (to !== undefined) s.scrollTop = to;
    return s.scrollHeight - s.scrollTop - s.clientHeight;
  }, top);
  for (const i of [1, 2, 3]) {
    await box.fill(`Question ${i}`);
    await page.getByRole('button', { name: 'Send' }).click();
    await expect(page.getByText(`Answer ${i}.`)).toBeVisible();
    await expect.poll(() => scroller()).toBeLessThan(48);
  }
  expect(await scroller(0)).toBeGreaterThan(400);
  const jump = page.getByRole('button', { name: 'Jump to latest' });
  await expect(jump).toBeVisible();
  await jump.click();
  await expect.poll(() => scroller()).toBeLessThan(48);
  await expect(jump).toHaveCount(0);
});
