import { expect, type Dialog, type Locator, type Page } from '@playwright/test';

/** Every control in `scope` (a dialog, popover or menu, which open in a portal
 * outside the page frame) is at least 44 px tall, and a dialog's buttons as
 * wide, as the frame makes a page's (ADR 0559). Checkboxes take their label's size. */
export async function expectTouchTargets(scope: Locator) {
  await expect(scope).toBeVisible();
  const small = await scope.evaluate(root => {
    const dialog = /dialog/.test(root.getAttribute('role') || '');
    const controls = root.querySelectorAll('button, select, summary, [role=menuitem], [role=option], input:not([type=checkbox]):not([type=radio])');
    return [...controls].flatMap(el => {
      // Layout size: a menu or dialog opens with a zoom, which a bounding box would include.
      const { offsetWidth: width, offsetHeight: height } = el as HTMLElement;
      if (!width || !height) return [];
      const narrow = dialog && el.tagName === 'BUTTON' && width < 43.5;
      return height < 43.5 || narrow ? [`${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim()} ${Math.round(width)}x${Math.round(height)}`] : [];
    });
  });
  expect(small).toEqual([]);
}

/** A tablet gives the page its own heading and the desktop width. A phone
 * keeps its one title in the top bar. */
export async function expectPageFrame(page: Page, title: string, maxWidth: number) {
  const tablet = page.viewportSize()!.width >= 768;
  const options = { name: title, level: 1, exact: true };
  const header = page.locator(tablet ? '[data-tour="page-header"]' : 'header:not([data-tour="page-header"])');
  await expect(header.getByRole('heading', options)).toBeVisible();
  await expect(page.getByRole('heading', options)).toHaveCount(1);
  const room = await page.locator('#satellite-page').evaluate(el => el.clientWidth);
  await expect.poll(() => page.locator('#satellite-page > div').evaluate(el => el.clientWidth))
    .toBe(Math.min(room, maxWidth));
}

/** read/board as the phone's Python answers it: the desktop's BoardData from
 * the phone's synced Board, with its Features beside the columns. */
type Card = { id: string; project: string; status: string; title: string; priority?: string } & Record<string, unknown>;

const STATUSES = ['backlog', 'ready', 'in_progress', 'review', 'done', 'cancelled'];
const NOW = Math.floor(Date.now() / 1000);

/** A card as the phone sends it: the desktop's public Task state, with what the test leaves out empty. */
export function phoneCard(card: Card) {
  return {
    description: '', kind: 'task', platform: null, position: null, acceptance: [], tags: [], assignees: [],
    feature: null, feature_title: null, blockers: [], open_blockers: [], tasks: [], blocking: [], blocked: null,
    holder: null, previous_holder: null, stalling: false, stale: false, worked_by: null, last_checkpoint: null,
    checkpoints: 0, comments: [], comment_count: 0, created_at: NOW - 86_400, created_by: { kind: 'user' },
    updated_at: NOW - 3600, ended_at: null, status_at: NOW - 3600, priority: 'P2', ...card,
  };
}

export function phoneBoard(tasks: Card[] = [], features: Card[] = []) {
  const projects = [...new Set([...tasks, ...features].map(t => t.project))].sort();
  const cards = tasks.map(phoneCard);
  return {
    workspace: 'default',
    columns: Object.fromEntries(STATUSES.map(status => [status, cards.filter(t => t.status === status)])),
    total: tasks.length,
    options: { projects, tags: [], assignees: [], holders: [], features: features.map(f => ({ id: f.id, title: f.title })) },
    autonomy: 'ready',
    features: features.map(f => phoneCard({ kind: 'feature', ...f })),
  };
}

/** read/task as the phone answers it: the desktop's TaskDetails from the
 * phone's synced Board, with the Question the person can answer. A comment
 * given as text is an agent's. */
export function phoneTask(card: Card & { comments?: unknown[] }, more: Record<string, unknown> = {}) {
  const comments = (card.comments ?? []).map((comment, i) => typeof comment === 'string'
    ? { id: `c${i}`, text: comment, to: [], by: { kind: 'agent', name: 'Ada', client: 'claude-code' }, at: NOW - 3600 + i }
    : comment);
  return {
    task: { ...phoneCard({ ...card, comments }), comment_count: comments.length, generation: 0 },
    history: [],
    handoff: { previous_holder: null, last_checkpoint: null, checkpoints: [], branch: null, commit: null, files: [], conversation: null },
    related: {},
    question: null,
    ...more,
  };
}

/** One of read/status's syncing pairs. */
type StatusPair = { name: string; workspace: string; last?: number | null; checked?: number | null; error?: string };

/** read/peers for the same pairs, as the phone's Python answers it: sync_pairs.pairs(public=True), the desktop's
 * PairedDevice that the tablet's device cards read (ADR 0560). */
export function phonePeers(pairs: StatusPair[] = []) {
  const now = Math.floor(Date.now() / 1000);
  return pairs.map((pair, i) => ({
    id: `pair-${i}`, peer: { hostname: pair.name, fingerprint: `fp${i}`, os: 'windows', user: 'ada' },
    workspace: 'default', remote_workspace: pair.workspace, relay: 'wss://relay.example.org', direction: 'both',
    enabled: true, lets_peer_answer: false, lets_peer_start: false, state: 'active', created_at: now,
    last_seen: pair.last ?? now, last_sync: pair.last ?? null, last_checked: pair.checked ?? null, last_error: pair.error ?? '',
  }));
}

const prompt = (id: string, preview: string) => ({ id, kind: 'permission', tool: 'Bash', description: null, preview, questions: [],
  suggestions: [], created_at: NOW - 60, expires_at: null });
const agent = (id: string, name: string, title: string, workspace: string, state = 'needs_answer', prompts: unknown[] = []) => ({
  id, client: 'claude-code', name, project: 'harbor', workspace, state, title, task: null, since: NOW - 60,
  question: state === 'needs_answer' ? `Bash: ${title}` : null, prompts,
  activity: { kind: 'asking', label: 'Needs your answer', detail: '', since: NOW - 60, long: false },
});
/** Workstation lets this phone answer its agents in team; MacBook lets it answer none. */
export const phoneWaitingAgents = (asking = true) => [
  { name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'], start_workspaces: [],
    report: { agents: [agent('a1', 'Field agent', 'Rate limits', 'team', asking ? 'needs_answer' : 'working', [prompt('perm', 'npm test')])] } },
  { name: 'MacBook', fingerprint: 'mb', online: true, answer_workspaces: [], start_workspaces: [],
    report: { agents: [agent('a2', 'Bo', 'Docs pass', 'atlas', 'needs_answer', [prompt('docs', 'npm run docs')])] } },
];

/** Whether typing `text` into `box` renders `target` again (T-w81en), and not the box alone. */
export async function rendersWhileTyping(target: Locator, box: Locator, text: string) {
  await box.focus();
  const before = await box.inputValue();
  return rendersDuring(target, async () => {
    await box.pressSequentially(text);
    await expect(box).toHaveValue(before + text);
  });
}

/** Whether React renders `target` again while `act` runs. React gives a host
 * element a new props object only when the component that renders it runs
 * again, so the same object afterwards means it stayed as it was. Whatever
 * renders it counts: on a slow machine also what the page reads by itself
 * meanwhile (T-hasft). It first waits for `target` to settle: a reply's words
 * gather for a while after it ends, and focus opens the keyboard, which draws
 * the page once. */
export async function rendersDuring(target: Locator, act: () => Promise<unknown>) {
  const mark = () => target.evaluate(element => {
    const key = Object.keys(element).find(name => name.startsWith('__reactProps$'))!;
    (window as unknown as { probe: unknown[] }).probe = [element, (element as unknown as Record<string, unknown>)[key]];
  });
  const rendered = () => target.evaluate(element => {
    const [probed, props] = (window as unknown as { probe: unknown[] }).probe;
    const key = Object.keys(element).find(name => name.startsWith('__reactProps$'))!;
    return probed !== element || (element as unknown as Record<string, unknown>)[key] !== props;
  });
  await expect.poll(async () => {
    await mark();
    await target.page().waitForTimeout(500);
    return rendered();
  }, { timeout: 10_000 }).toBe(false);
  await mark();
  await act();
  // What arrived last is drawn by the next frame.
  await target.page().evaluate(() => new Promise(done => requestAnimationFrame(() => setTimeout(done))));
  return rendered();
}

export type NativePayload = { op: string; fingerprint: string; body: Record<string, unknown>; own?: true };
let tokens = 0;

/** Answers one agent action's prompt as Ranyar does (ADR 0594): a token at once,
 * then `reply` under it once it settles; null cancels Android's confirmation. */
export async function answerNative(dialog: Dialog, reply: unknown) {
  const page = dialog.page()!;
  const token = `token-${++tokens}`;
  await dialog.accept(token);
  const answer = await reply;
  await page.evaluate(detail => { dispatchEvent(new CustomEvent('ranyar-agent-reply', { detail })); },
    { token, reply: answer === null ? null : JSON.stringify(answer) });
}

/** Answers each native confirmation with `reply(payload)`, or what it resolves to, and keeps the payloads. */
export function native(page: Page, reply: (payload: NativePayload) => unknown) {
  const payloads: NativePayload[] = [];
  page.on('dialog', async dialog => {
    expect(dialog.message()).toBe('agent');
    const payload = JSON.parse(dialog.defaultValue());
    payloads.push(payload);
    await answerNative(dialog, reply(payload));
  });
  return payloads;
}

/** Ranyar's side of Android's Back (ADR 0695), from the moment it marks its page: `goes` is what the page last told it,
 * and `press` goes back, and says whether the page left that to Android, which then leaves Ranyar. */
export async function androidBack(page: Page) {
  const host = {
    goes: false,
    press: () => page.evaluate(() => dispatchEvent(new Event('ranyar-back', { cancelable: true }))),
  };
  page.on('dialog', async dialog => {
    if (dialog.message() === 'back') host.goes = dialog.defaultValue() === 'on';
    await dialog.accept('').catch(() => {});  // the page may tell it once more as the test ends
  });
  await page.evaluate(() => { document.documentElement.dataset.ranyarBars = ''; dispatchEvent(new Event('ranyar-bars')); });
  return host;
}

/** Ranyar's side of dictation (ADR 0628): it answers `dictate` at once with a token, and the test says what the
 * person says. Other prompts go to `others`. */
export function dictation(page: Page, others: (dialog: Dialog) => Promise<unknown> = dialog => dialog.accept('')) {
  const tell = (token: string, detail: object) => page.evaluate(detail => {
    dispatchEvent(new CustomEvent('ranyar-dictation', { detail }));
  }, { token, ...detail });
  const host = {
    /** The dictations the page started, and those it asked to stop. */
    started: [] as string[], stopped: [] as string[],
    listening: () => tell(host.started.at(-1)!, { listening: true }),
    say: (text: string, token = host.started.at(-1)!) => tell(token, { text }),
    end: (error: string | null = null, token = host.started.at(-1)!) => tell(token, { ended: true, error }),
  };
  page.on('dialog', async dialog => {
    if (dialog.message() === 'dictate') {
      host.started.push(`dictation-${++tokens}`);
      await dialog.accept(host.started.at(-1));
    } else if (dialog.message() === 'stop-dictation') {
      host.stopped.push(dialog.defaultValue());
      await dialog.accept('');
    } else await others(dialog);
  });
  return host;
}

/** Ranyar's side of a spoken conversation (Conversation.kt), played by the test: it notes what the page asks of it
 * (`start`, `tap`, `mute`, `end`) and what it gives Echo to say, and tells the page what was heard. `reply` answers its
 * other prompts. */
export function spoken(page: Page, start: object = { token: 't1' }, reply: (message: string) => string = () => '') {
  const asked: string[] = [];
  const said: { number: number; text: string; last: boolean }[] = [];
  let number = 0;
  page.on('dialog', async dialog => {
    if (dialog.message() === 'talk-say') said.push(JSON.parse(dialog.defaultValue()));
    else asked.push(`${dialog.message()} ${dialog.defaultValue()}`);
    await dialog.accept(dialog.message() === 'talk' && dialog.defaultValue() === 'start' ? JSON.stringify(start) : reply(dialog.message()));
  });
  const tell = (detail: object, token = 't1') => page.evaluate(told => {
    window.dispatchEvent(new CustomEvent('ranyar-talk', { detail: told }));
  }, { token, ...detail });
  return {
    asked, said, tell,
    panel: page.getByRole('region', { name: 'Conversation with Echo' }),
    /** A whole question, with what Echo itself answered to it. */
    ask: async (words: string, answer: string | null = null) => { await tell({ asked: words, number: ++number, said: answer }); return number; },
    /** What Echo was given to say to question `n`, joined. */
    answer: (n: number) => said.filter(s => s.number === n).map(s => s.text).join(''),
  };
}
