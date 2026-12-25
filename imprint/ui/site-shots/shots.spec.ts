import { mkdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Frame, type Page } from '@playwright/test';
import { fakePhone } from '../tests/phone-fixtures';
import { detail, mockPresent, startPresenting } from '../tests/present-fixtures';
import { answerNative } from '../tests/satellite-fixtures';
import { PRICING } from '../tests/site-shots-data';
import { base } from '../tests/ui-fixtures';

// The website's and the guides' screenshots (site/src/assets/shots), taken by
// scripts/site-shots.py from the demo workspace in scripts/site_shots_demo.py.
// Each test's name starts with its file's name in brackets. The desktop pages
// and the phone's read the same demo server; only a live presentation and
// Android's side of Ranyar are staged here.

const DEMO = JSON.parse(readFileSync(process.env.SITE_SHOTS_DEMO!, 'utf8')) as {
  tasks: Record<string, string>; chat: string; question: string; options: string[]; search: string };
const OUT = process.env.SITE_SHOTS_OUT!;
const SECRET = process.env.SITE_SHOTS_SECRET!;
const DESKTOP = { width: 1600, height: 1000 };
// S7 deliberately uses a phone viewport at 2× scale. At the standard 1600×1000,
// Ranyar would replace the phone's bottom bar with the tablet sidebar shown in S8.
const PHONE = { width: 412, height: 915 };
/** What no picture may show: Task and other ids, hashes, devices' fingerprints, scores, paths, environment variables. */
const INTERNALS = [/\b[TACF]-[0-9a-z]{5}\b/, /\b[0-9a-f]{12,}\b/, /\b(?=[a-f]*\d)(?=\d*[a-f])[0-9a-f]{8}\b/, /\b0\.\d{2,}\b/, /(^|\s)(~|\/home|\/Users|[A-Z]:\\)[\\/]/, /\b[A-Z]{3,}_[A-Z_]{2,}\b/, /127\.0\.0\.1|localhost/];

test.use({ viewport: DESKTOP, deviceScaleFactor: 2, colorScheme: 'light' });

/** The Board's own fold of Needs you, so its columns fill the picture. */
const foldNeedsYou = (page: Page) => page.addInitScript(() => localStorage.setItem('imprint.board.needs-you-folded', '1'));

async function visit(page: Page, path: string) {
  // Without the pop-ups about the Board's news, which would cover a corner.
  await page.route('**/api/tasks/inbox', route => route.fulfill({ json: { workspace: 'default', comments: [], review: [] } }));
  await foldNeedsYou(page);
  const [address, hash = ''] = path.split('#');
  await page.goto(`${address}#${hash ? `${hash}&` : ''}dashboard=${SECRET}`);
}

/** Leave Task ids and devices' fingerprints out of the picture: the app shows them beside a title or a name, and they mean nothing to a reader. */
async function withoutIds(page: Page) {
  await page.evaluate(() => {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const nodes: Text[] = [];
    while (walker.nextNode()) nodes.push(walker.currentNode as Text);
    for (const node of nodes) {
      const text = node.data;
      if (/^\s*(T-[0-9a-z]{5}|[0-9a-f]{8})\s*$/.test(text)) node.parentElement!.style.display = 'none';
      else if (/\bT-[0-9a-z]{5}\b/.test(text)) node.data = text.replace(/\bT-[0-9a-z]{5}\b[\s·:,]*/g, '');
    }
  });
}

type Clip = { x: number; y: number; width: number; height: number };

/** Take the picture once nothing moves, and refuse one that shows internals. `scope` is the part a clip keeps. */
async function shot(page: Page, name: string, { clip, scope = 'body' }: { clip?: Clip; scope?: string } = {}) {
  await page.mouse.move(1, 1);
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
  await page.evaluate(() => document.fonts.ready);
  await page.evaluate(() => Promise.all(document.getAnimations()
    .filter(animation => animation.effect?.getComputedTiming().iterations !== Infinity)
    .map(animation => animation.finished.catch(() => undefined))));
  await withoutIds(page);
  const text = await page.locator(scope).innerText();
  for (const internal of INTERNALS) expect(text.match(internal)?.[0], `${name} shows an internal`).toBeUndefined();
  expect(text, `${name} is about Istaryo's own insides`).not.toMatch(/qdrant/i);
  mkdirSync(OUT, { recursive: true });
  await page.screenshot({ path: join(OUT, `${name}.png`), animations: 'disabled', caret: 'hide', clip });
}

const needsYou = (page: Page) => page.locator('[data-tour="home-needs-you"]');

for (const scheme of ['light', 'dark'] as const) {
  const suffix = scheme === 'dark' ? '-dark' : '';
  test.describe(() => {
    test.use({ colorScheme: scheme });

    test(`[home${suffix}] what needs Alice, who is working and what was learned`, async ({ page }) => {
      // Only the advanced Home says how many agents are at work.
      await page.route('**/api/ui', route => route.fulfill({ json: { mode: 'advanced', tutorials: false } }));
      await visit(page, '/');
      await expect(needsYou(page)).toContainText('Needs you (2)');
      await expect(page.getByText('3 working')).toBeVisible();
      await expect(page.getByText('Planning the Northwind demo')).toBeVisible();
      // Past the page's title, so what was added today is in the picture too.
      await needsYou(page).evaluate(card => {
        card.style.scrollMarginTop = '12px';
        card.scrollIntoView({ block: 'start' });
      });
      await expect(page.getByText('Why the map loads slowly on a phone')).toBeInViewport({ ratio: 1 });
      await shot(page, `home${suffix}`);
    });

    test(`[board${suffix}] Tasks in each column, Ada and Cy at work`, async ({ page }) => {
      await visit(page, '/agents/#board');
      await expect(page.getByText('Resume an upload after the connection drops').first()).toBeVisible();
      await expect(page.getByRole('button', { name: 'Needs you (2)' })).toBeVisible();
      await expect(page.getByText('Dispatcher', { exact: true })).toHaveCount(0);
      await shot(page, `board${suffix}`);
    });
  });
}

test('[search] a question answered with its two sources', async ({ page }) => {
  await visit(page, `/search/?q=${encodeURIComponent(DEMO.search)}`);
  await expect(page.getByRole('status').filter({ hasText: '2 results' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Memory details' })).toContainText('Why twice');
  await shot(page, 'search');
});

test('[agent] Ada\'s conversation, waiting for an answer', async ({ page }) => {
  await visit(page, '/agents/#live');
  await page.locator('li[data-agent="ada"]').getByRole('button', { name: 'Conversation' }).click();
  await expect(page.getByRole('dialog', { name: 'Ada' })).toContainText(DEMO.question);
  await shot(page, 'agent');
});

test('[devices] sam-workstation and Alice\'s phone, paired with this laptop', async ({ page }) => {
  await visit(page, '/sync/');
  await expect(page.getByText('sam-workstation').first()).toBeVisible();
  await shot(page, 'devices');
});

test.describe(() => {
  // A close-up in the other pictures' size, without the rest of Settings around it.
  const width = 1280;
  test.use({ viewport: { width: 1560, height: 1400 }, deviceScaleFactor: DESKTOP.width * 2 / width });
  test('[connected-agents] the agents on this computer', async ({ page }) => {
    await visit(page, '/settings/#connected-agents');
    await expect(page.getByText('3 of 10 use Istaryo on this computer')).toBeVisible();
    const card = (await page.locator('#connected-agents').boundingBox())!;
    const height = width * DESKTOP.height / DESKTOP.width;
    await shot(page, 'connected-agents', { scope: '#connected-agents',
      clip: { x: card.x - (width - card.width) / 2, y: card.y - 12, width, height } });
  });
});

test('[echo] a spoken question answered, and the reminder set from it', async ({ page }) => {
  await visit(page, `/chat/?session=${DEMO.chat}`);
  await expect(page.getByText('Remind me an hour before.')).toBeVisible();
  await expect(page.getByText('Set a reminder', { exact: true })).toBeInViewport({ ratio: 1 });
  await shot(page, 'echo');
});

test('[add-to-memory] the ways to add something, on Home', async ({ page }) => {
  await visit(page, '/');
  await expect(needsYou(page)).toContainText('Needs you (2)');
  const ways = page.getByRole('group', { name: 'Add to memory' });
  await expect(ways).toBeVisible();
  await expect(page.getByText('Planning the Northwind demo')).toBeVisible();
  await ways.evaluate(element => element.scrollIntoView({ block: 'center' }));
  await shot(page, 'add-to-memory');
});

test('[reminders] the reminder Echo set', async ({ page }) => {
  await visit(page, '/reminders/');
  await expect(page.getByText('Northwind demo at 10:00').first()).toBeVisible();
  await shot(page, 'reminders');
});

test('[recordings] a new recording, and two finished ones with their transcripts', async ({ page }) => {
  await visit(page, '/recordings/');
  await expect(page.getByRole('listitem', { name: 'Call with Northwind' }).getByRole('button', { name: 'Transcript' })).toBeVisible();
  await shot(page, 'recordings');
});

/** The Northwind page as Alice's Artifact, with what a live presentation needs. */
async function northwind(page: Page) {
  await base(page, { mode: 'simple', tutorials: false });
  const state = await mockPresent(page, { name: 'Alice', entry: PRICING });
  const ours = () => JSON.parse(JSON.stringify(detail()).replaceAll('Workbench', 'alice-laptop').replaceAll('"project":"site"', '"project":"harbor"'));
  await page.route(/\/api\/artifacts\/A-plans(\?.*)?$/, route => route.fulfill({ json: ours() }));
  await page.route(/\/api\/artifacts\/A-plans\/links(\?.*)?$/, route => {
    const now = ours();
    return route.fulfill({ json: { ...now, links: now.links.map((link: Record<string, unknown>) => ({ ...link, url: 'https://northwind-pricing.share.example.com' })) } });
  });
  return state;
}

/** The page asks for Inter, which this machine may not have: bring the dashboard's own. */
const withInter = (frame: Frame) => frame.evaluate(async font => {
  const inter = new FontFace('Inter', Uint8Array.from(atob(font), c => c.charCodeAt(0)), { weight: '100 900' });
  document.fonts.add(await inter.load());
}, readFileSync(join(__dirname, '..', 'src', 'app', 'fonts', 'Inter-Variable.ttf')).toString('base64'));

test('[share] a Northwind page with a live Public link', async ({ page }) => {
  await northwind(page);
  await page.goto('/artifacts/?id=A-plans');
  await expect(page.frameLocator('iframe').first().getByText('Simple plans for every team')).toBeVisible();
  await withInter(page.frames().find(frame => frame !== page.mainFrame())!);
  await page.getByRole('button', { name: /^Share/ }).first().click();
  await expect(page.getByRole('list', { name: 'Links at a glance' })).toBeVisible();
  await shot(page, 'share');
});

test('[present] Alice presents a Northwind page to three visitors', async ({ page }) => {
  const state = await northwind(page);
  const frame = await startPresenting(page, state);
  await withInter(frame);
  await page.getByRole('button', { name: 'Close the panel' }).click();
  const visitor = (id: number, name: string) => ({ id, name, following: true, hidden: false, touch: false, where: null });
  const people = [visitor(9, 'Sam'), visitor(12, 'Mia'), visitor(21, 'Northwind')];
  state.push({ type: 'visitors', count: people.length });
  state.push({ type: 'presence', visitors: people });
  const button = await frame.evaluate(() => {
    const box = document.querySelector('.plan.hot button')!.getBoundingClientRect();
    return { x: box.x + box.width * 0.7, y: box.y + box.height * 0.5 };
  });
  const element = (path: string, x: number, y: number) => ({ type: 'element', path, x, y });
  state.push({ type: 'pointers', p: [
    { id: 9, at: { page: 'index.html', spot: element('header:nth-of-type(1) > h1:nth-of-type(1)', 0.8, 0.3), view: { x: 420, y: 205 } } },
    { id: 12, at: { page: 'index.html', spot: element('section:nth-of-type(1) > div:nth-of-type(2) > button:nth-of-type(1)', 0.5, 0.5), view: button } },
    { id: 21, at: { page: 'index.html', spot: element('section:nth-of-type(1) > div:nth-of-type(3)', 0.6, 0.3), view: { x: button.x + 345, y: button.y - 150 } } },
  ] });
  await expect(page.locator('[data-presence-pointer]')).toHaveCount(3);
  await shot(page, 'present');
});

type LivePrompt = { id: string; answered?: boolean; answered_from?: string | null };
type LiveAgent = { id: string; prompts?: LivePrompt[] };
type LivePeer = { report: { agents: LiveAgent[] } };

/** Ranyar's page, its views answered from the demo server: the same Board, agents and Needs you as the desktop's. */
async function ranyar(page: Page) {
  const read = async (path: string) => (await page.request.get(`/api/${path}`, { headers: { 'X-Imprint-Dashboard': SECRET } })).json();
  const [board, live, needs, features] = await Promise.all(['tasks/board', 'agents/live', 'tasks/needs-you', 'tasks/features'].map(read));
  const now = Date.now() / 1000;
  const laptop = { name: 'alice-laptop', workspace: 'default', last: now - 60, error: '', active: false };
  const livePeers: LivePeer[] = [{ name: laptop.name, fingerprint: 'alice', online: true, answer_workspaces: ['default'],
    start_workspaces: ['default'], report: live } as LivePeer];
  const phone = await fakePhone(page, {
    status: { pairs: [laptop], pairing: {}, push: null }, history: [], summary: { state: 'none' },
    peers: [{ id: 'pair-alice', peer: { hostname: laptop.name, fingerprint: 'alice', os: 'linux', user: 'alice' }, workspace: 'default',
      remote_workspace: 'default', relay: '', direction: 'both', enabled: true, lets_peer_answer: true, lets_peer_start: true, state: 'active',
      created_at: now, last_seen: now, last_sync: now - 60, last_checked: now - 60, last_error: '' }],
    live: livePeers,
    needs: (needs.rows as { kind: string }[]).filter(row => row.kind !== 'answer'),
    board: { ...board, features: (features.features ?? []).map((entry: { feature: unknown }) => entry.feature) },
    progress: { projects: [], features: [] },
  });
  await foldNeedsYou(page);
  await page.goto('/satellite/#dashboard=unlock');
  return { ...phone, live: livePeers };
}

test.describe(() => {
  test.use({ viewport: PHONE });
  test('[ranyar-phone] the same question, answered from the phone', async ({ page }) => {
    const phone = await ranyar(page);
    await expect(page.getByText(DEMO.question).first()).toBeVisible();
    // Submit and confirm: Needs you then shows the question answered, which is what S7 is for.
    page.on('dialog', async dialog => {
      expect(dialog.message()).toBe('agent');
      const payload = JSON.parse(dialog.defaultValue()) as {
        op: string; fingerprint: string; body: { prompt: string; answer: { decision: string; answers: { options: number[] }[] } } };
      expect(payload).toMatchObject({ op: 'answer', fingerprint: 'alice',
        body: { prompt: 'paused-upload', answer: { decision: 'answer', answers: [{ options: [0] }] } } });
      const prompt = phone.live[0].report.agents.find(agent => agent.id === 'ada')?.prompts?.[0];
      if (prompt) prompt.answered = true;
      await answerNative(dialog, { state: 'delivered' });
    });
    await page.getByRole('button', { name: DEMO.options[0] }).click();
    await expect(page.getByRole('button', { name: 'Answer', exact: true })).toBeEnabled();
    await page.getByRole('button', { name: 'Answer', exact: true }).click();
    await expect(page.getByTestId('prompt-answered')).toHaveText('Answered · waiting for Claude Code to go on.');
    await expect(page.getByRole('button', { name: 'Answer', exact: true })).toHaveCount(0);
    await expect(page.locator('[data-sonner-toast]')).toHaveCount(0);
    await shot(page, 'ranyar-phone');
    expect(phone.laptop).toEqual([]);
  });
});

test('[ranyar-tablet] the same Board on a tablet', async ({ page }) => {
  const phone = await ranyar(page);
  await page.getByRole('complementary').getByRole('button', { name: /^Board(,|$)/ }).first().click();
  await expect(page.getByText('Resume an upload after the connection drops').first()).toBeVisible();
  await expect(page.getByRole('button', { name: 'Needs you (2)' })).toBeVisible();
  await shot(page, 'ranyar-tablet');
  expect(phone.laptop).toEqual([]);
});
