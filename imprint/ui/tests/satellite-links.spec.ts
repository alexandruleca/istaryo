import { expect, test, type Page } from '@playwright/test';
import { linkTarget } from '../src/app/satellite/links';
import { NOW, phoneArtifacts, type FakeArtifact } from './satellite-artifacts-fixtures';
import { phoneBoard, phoneTask } from './satellite-fixtures';

// Links in Ranyar (T-ej1qx): the laptop's dashboard is at a 127.0.0.1 the phone does not have, so its links open on
// Ranyar's own pages, and other web addresses open in Android's browser.
const DASHBOARD = 'http://127.0.0.1:8420';
const SIZES = { tablet: { width: 1500, height: 900 }, phone: { width: 412, height: 915 } };

const REPORT: FakeArtifact = {
  id: 'A-r7k2m', title: 'Roadmap review', description: 'What ships next.', kind: 'document', project: 'harbor',
  versions: [
    { id: 'v2222222222', number: 2, note: 'December numbers', files: { 'report.md': 'The second draft.' } },
    { id: 'v1111111111', number: 1, files: { 'report.md': `The first draft. See [the plan](${DASHBOARD}/artifacts/?id=A-p2q9w).` } },
  ],
  comments: [
    { id: 'C-one', version: 'v2222222222', text: `Match ${DASHBOARD}/artifacts/?id=A-p2q9w, please.`, at: NOW - 60 },
    { id: 'C-two', version: 'v2222222222', text: 'See https://visitor.example.org/offer', at: NOW - 30, visitor: 'Sam' },
  ],
};
const PLAN: FakeArtifact = {
  id: 'A-p2q9w', title: 'The plan', description: 'Three steps.', kind: 'document', project: 'harbor',
  versions: [{ id: 'v3333333333', number: 1, files: { 'plan.md': 'Step one.' } }], comments: [],
};
const REPORT_LINK = `${DASHBOARD}/artifacts/?id=A-r7k2m`;
const NOTE = 'd'.repeat(32);
const ANSWER = [
  `I published [the report](${DASHBOARD}/artifacts/?id=A-r7k2m&v=v1111111111).`,
  `[Lost Version](${DASHBOARD}/artifacts/?id=A-r7k2m&v=v9999999999)`, `[Lost Artifact](${DASHBOARD}/artifacts/?id=A-zzzzz)`,
  `[The Task](${DASHBOARD}/agents/?task=T-d3e4f#board)`, `[The Note](http://localhost:8420/notes/?note=${NOTE})`,
  `[Board](${DASHBOARD}/agents/#board)`, `[Settings](${DASHBOARD}/settings/#settings-chat)`, '[Preview](http://localhost:3000/)',
  '[Docs](https://example.org/guide?a=1#top)', '[Mail](mailto:ada@example.org)',
].join('\n\n');
const agent = {
  id: 'a1', client: 'claude-code', name: 'Ada', project: 'harbor', workspace: 'team', state: 'idle', title: 'Rate limits',
  started_at: NOW - 600, last_seen: NOW - 5, task: null, dispatched: null, prompts: [],
  activity: { kind: 'idle', label: 'Idle', detail: '', since: NOW - 5, long: false },
};

async function open(page: Page, size: keyof typeof SIZES, outside: string | null = '') {
  await page.setViewportSize(SIZES[size]);
  // Android answers the page's prompt: "" once its browser opens, what stopped it otherwise. A browser gives null.
  await page.addInitScript((answer) => {
    const asked: string[] = [];
    Object.assign(window, { asked, opened: [] as string[] });
    window.prompt = (message, value) => { if (message !== 'open-link') return null; asked.push(value!); return answer; };
    window.open = (url) => { (window as unknown as { opened: string[] }).opened.push(String(url)); return null; };
  }, outside);
  const phone = await phoneArtifacts(page, [REPORT, PLAN], {
    status: { pairs: [{ name: 'Workstation', workspace: 'team', last: NOW - 120, error: '', active: false }], pairing: {} },
    chats: { device: 'Workstation', home: [{ id: 'c1', title: 'Launch day', updated_at: NOW, kind: 'chat', device: 'fp' }], phone: [] },
    home: { device: 'Workstation', cloud: null, keeps: true },
    'chat-open': { messages: [{ role: 'user', content: 'Is it ready?' }, { role: 'assistant', content: ANSWER }] },
    live: [{ name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'], start_workspaces: [], report: { agents: [agent] } }],
    conversation: { client: 'claude', start: 0, next: 9, size: 9, more_before: false, transcript: true, messages: [],
      entries: [{ kind: 'reply', id: '1:r', at: NOW - 60, text: ANSWER }] },
    board: phoneBoard([{ id: 'T-d3e4f', project: 'harbor', status: 'review', title: 'Cap the retries' }]),
    task: phoneTask({ id: 'T-d3e4f', project: 'harbor', status: 'review', title: 'Cap the retries',
      comments: [`T-d3e4f: look at ${REPORT_LINK}.`] }),
    list: { notes: [], total: 0, projects: {}, trashed: 0 },
    get: { id: NOTE, title: 'Van service', body: 'Call the garage.', revision: 1, project: 'home', edited_at: NOW },
  });
  return { ...phone, web: () => page.evaluate(() => (window as unknown as { asked: string[] }).asked),
    tabs: () => page.evaluate(() => (window as unknown as { opened: string[] }).opened) };
}

/** The chat with the answer's links. */
async function chat(page: Page) {
  if (page.viewportSize()!.width < 768) await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'Ask' }).click();
  await page.getByRole('button', { name: 'Launch day' }).click();
  await expect(page.getByText('I published')).toBeVisible();
}
const link = (page: Page, name: string) => page.getByRole('link', { name, exact: true });
const viewer = (page: Page) => page.getByRole('region', { name: 'Artifact' });

for (const size of Object.keys(SIZES) as (keyof typeof SIZES)[]) test.describe(`on a ${size}`, () => {
  test('a chat\'s link opens its Artifact at the Version it names, and Back returns to that chat', async ({ page }) => {
    const { web } = await open(page, size);
    await chat(page);
    await link(page, 'the report').click();
    await expect(viewer(page).getByText('The first draft.')).toBeVisible();
    await expect(viewer(page).getByText('You are looking at v1. The latest is v2.')).toBeVisible();
    // A link inside it goes on to another, and each Back takes one step.
    await link(page, 'the plan').click();
    await expect(viewer(page).getByText('Step one.')).toBeVisible();
    await page.getByRole('button', { name: 'Back to Artifacts' }).click();
    await expect(viewer(page).getByText('The first draft.')).toBeVisible();
    await page.getByRole('button', { name: 'Back to Ask' }).click();
    await expect(page.getByText('I published')).toBeVisible();
    await expect(page.getByText('Is it ready?')).toBeVisible();
    expect(await web()).toEqual([]);
  });

  test('a Version or an Artifact this device does not have says so', async ({ page }) => {
    await open(page, size);
    await chat(page);
    await link(page, 'Lost Version').click();
    await expect(viewer(page).getByText('The Version this link names is not on this device yet. This is the latest here, v2.')).toBeVisible();
    await expect(viewer(page).getByText('The second draft.')).toBeVisible();
    await page.getByRole('button', { name: 'Back to Ask' }).click();
    await link(page, 'Lost Artifact').click();
    await expect(viewer(page).getByRole('alert')).toContainText('A-zzzzz is not on this device.');
    await page.getByRole('button', { name: 'Back to Ask' }).click();
    await expect(page.getByText('I published')).toBeVisible();
  });

  test('a session\'s link returns to that session', async ({ page }) => {
    await open(page, size);
    if (size === 'phone') await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'Agents' }).click();
    await page.getByRole('button', { name: /Rate limits/ }).first().click();
    await link(page, 'the report').click();
    await expect(viewer(page).getByText('The first draft.')).toBeVisible();
    await page.getByRole('button', { name: 'Back to Agents' }).click();
    await expect(page.getByRole('heading', { name: 'Rate limits', level: 1 })).toBeVisible();
    await expect(page.getByText('I published')).toBeVisible();
  });

  test('links to a Task, a Note and a page open there, and a Task\'s comment links its Artifact', async ({ page }) => {
    await open(page, size);
    await chat(page);
    await link(page, 'The Note').click();
    await expect(page.getByRole('textbox', { name: 'Note', exact: true })).toHaveValue('Call the garage.');
    await openChatAgain(page);
    await link(page, 'Board').click();
    await expect(page.getByRole('heading', { name: 'Board', level: 1 })).toBeVisible();
    await openChatAgain(page);
    await link(page, 'The Task').click();
    await expect(page.getByText('Cap the retries').first()).toBeVisible();
    await link(page, REPORT_LINK).click();
    await expect(viewer(page).getByText('The second draft.')).toBeVisible();
    await page.getByRole('button', { name: 'Back to Board' }).click();
    await expect(link(page, REPORT_LINK)).toBeVisible();
  });

  test('a Task opened on the Board comes back after its link', async ({ page }) => {
    await open(page, size);
    if (size === 'phone') await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'More' }).click();
    await page.getByRole('navigation', { name: size === 'phone' ? 'More pages' : 'Pages' }).getByRole('button', { name: /^Board(,|$)/ }).click();
    await page.getByRole('button', { name: 'Cap the retries' }).first().click();
    await link(page, REPORT_LINK).click();
    await expect(viewer(page).getByText('The second draft.')).toBeVisible();
    await page.getByRole('button', { name: 'Back to Board' }).click();
    await expect(link(page, REPORT_LINK)).toBeVisible();
  });

  test('a web link opens in Android\'s browser, and what only the laptop shows says so', async ({ page }) => {
    const { web, tabs } = await open(page, size);
    const address = page.url();
    await chat(page);
    await link(page, 'Docs').click();
    expect(await web()).toEqual(['https://example.org/guide?a=1#top']);
    for (const [name, says, url] of [
      ['Settings', 'This opens on your laptop, not here', `${DASHBOARD}/settings/#settings-chat`],
      ['Preview', 'This opens on your laptop, not here', 'http://localhost:3000/'],
      ['Mail', 'Ranyar cannot open this link', 'mailto:ada@example.org']]) {
      await link(page, name).click();
      const toast = page.locator('[data-sonner-toast]').filter({ hasText: url });
      await expect(toast).toContainText(says);
      await expect(toast.getByRole('button', { name: 'Copy' })).toBeVisible();
    }
    expect(await web()).toHaveLength(1);
    expect(await tabs()).toEqual([]);
    expect(page.url()).toBe(address.split('#')[0]);
  });
});

/** Back to the chat from another page, as the shell opens it. */
async function openChatAgain(page: Page) {
  if (page.viewportSize()!.width < 768) await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'Ask' }).click();
  await page.getByRole('button', { name: 'Launch day' }).click();
  await expect(page.getByText('I published')).toBeVisible();
}

test('an Artifact\'s Comment links its addresses, but a visitor\'s stay text', async ({ page }) => {
  await open(page, 'tablet');
  await chat(page);
  await link(page, 'Lost Version').click();
  await expect(viewer(page).getByText('See https://visitor.example.org/offer')).toBeVisible();
  await expect(link(page, 'https://visitor.example.org/offer')).toHaveCount(0);
  await link(page, `${DASHBOARD}/artifacts/?id=A-p2q9w`).click();
  await expect(viewer(page).getByText('Step one.')).toBeVisible();
});

test('what Android could not open is said, and another browser opens a tab', async ({ page, context }) => {
  await open(page, 'tablet', 'No app on this device opens web links');
  await chat(page);
  await link(page, 'Docs').click();
  await expect(page.locator('[data-sonner-toast]')).toContainText('No app on this device opens web links');
  const other = await context.newPage();
  const { tabs } = await open(other, 'tablet', null);
  await chat(other);
  await link(other, 'Docs').click();
  expect(await tabs()).toEqual(['https://example.org/guide?a=1#top']);
});

test('where an address leads', () => {
  const here = 'http://127.0.0.1:41234/satellite/#x';
  const to = (href: string) => linkTarget(href, here);
  // Any loopback host and port, by the path and the id.
  for (const host of ['127.0.0.1:8420', 'localhost:9000', '127.0.0.9', '[::1]:8420', 'istaryo.localhost:80', '127.0.0.1:41234'])
    expect(to(`http://${host}/artifacts/?id=A-r7k2m&v=v1111111111&workspace=team`)).toEqual({ kind: 'artifact', id: 'A-r7k2m', version: 'v1111111111' });
  expect(to(`${DASHBOARD}/artifacts?id=A-r7k2m`)).toEqual({ kind: 'artifact', id: 'A-r7k2m', version: undefined });
  expect(to(`${DASHBOARD}/artifacts/?id=../x`)).toEqual({ kind: 'page', page: 'Artifacts' });
  expect(to('/agents/?task=T-d3e4f#board')).toEqual({ kind: 'task', id: 'T-d3e4f' });
  expect(to(`${DASHBOARD}/agents/#needs-you`)).toEqual({ kind: 'page', page: 'Needs you' });
  expect(to(`${DASHBOARD}/`)).toEqual({ kind: 'page', page: 'Home' });
  // Another program's page on the laptop is not Istaryo's.
  for (const href of ['http://localhost:3000/', 'http://localhost:3000/chat/', `${DASHBOARD}/queue/`, `${DASHBOARD}/artifacts/x/`])
    expect(to(href)).toEqual({ kind: 'laptop', url: href });
  // Only what the browser's own rules call another host is one.
  for (const href of ['https://example.org/artifacts/?id=A-r7k2m', 'http://127.0.0.1.example.org/', 'https://localhost.example.org/'])
    expect(to(href)).toEqual({ kind: 'web', url: href });
  for (const href of ['mailto:ada@example.org', 'javascript:alert(1)', 'intent://x#Intent;end', 'file:///etc/hosts', 'https://'])
    expect(to(href)?.kind).toBe('none');
  // The page's own places and files are left to it.
  for (const href of ['#top', '/artifact/key/A-r7k2m/v1/a.png', '/api/satellite/x', 'blob:http://127.0.0.1:41234/x'])
    expect(to(href)).toBeUndefined();
});
