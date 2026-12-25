import { test, expect, type Page } from '@playwright/test';
import { attach, chips, png, transfer, type PickedFile } from './attachment-fixtures';
import { base } from './ui-fixtures';

// Images and files with a message to a coding agent (T-nxm5g), on the desktop: a hosted session's message box
// (ADR 0596), a session started in a terminal on this device (ADR 0601) and a paired device's agents, answered by
// mocks of the API those records describe.

const now = Date.now() / 1000;
const MB = 1024 * 1024;
const TAKES = { images: true, documents: true, max_files: 6, max_image_bytes: 2 * MB, max_text_bytes: 256 * 1024, max_document_bytes: 10 * MB };
const PICTURE = png(320, 240, [70, 130, 180, 255]);

const text = (name: string, content: string, mimeType = 'text/plain'): PickedFile => ({ name, mimeType, buffer: Buffer.from(content) });
const image = (name: string, width: number, height: number): PickedFile => ({ name, mimeType: 'image/png', buffer: png(width, height, [90, 140, 200, 255]) });
type Posted = { text: string; now?: boolean; attachments?: { name: string; mime: string; data: string }[] };
/** What a posted body carried, without the bytes. */
const named = (body: Posted) => ({ ...body, attachments: body.attachments?.map(({ name, mime }) => ({ name, mime })) });
/** The files of a posted message as the server lists them back: ids, kinds and sizes, never their content. */
const listed = (body: Posted) => (body.attachments ?? []).map((file, i) => ({
  id: `f${i + 1}`, name: file.name, kind: file.mime.startsWith('image/') ? 'image' : 'text', mime: file.mime,
  size: Buffer.from(file.data, 'base64').length, ...(file.mime.startsWith('image/') ? { width: 400, height: 300 } : {}),
}));

function agent(over: Record<string, unknown>) {
  return {
    id: 's1', board_session: 'conversation:c1', name: 'grimforge', client: 'claude-code', client_version: '2.1', model: 'claude-opus-5-5',
    directory: '/home/alex/code/shop', project: 'shop', workspace: 'default', pid: 100, started_at: now - 3600, last_seen: now,
    state: 'working', activity: { kind: 'testing', label: 'Testing', detail: 'pytest -q', since: now - 40, long: false },
    task: null, dispatched: null, actions: [], transcript: true, last_call_at: null, tokens: null, messages: [], attachments: TAKES,
    ...over,
  };
}

function device(over: Record<string, unknown> = {}) {
  return { fingerprint: 'bbbbbbbb', name: 'buildbox', online: true, since: now - 3600, seen_at: now - 1, report_at: now - 2,
    answer_workspaces: ['default'], attachments: true, agents: [], counts: { needs_answer: 0, waiting: 0, working: 1, idle: 0 },
    truncated: 0, error: null, ...over };
}

async function live(page: Page, agents: object[], devices: object[] = []) {
  await page.route('**/api/agents/live', route => route.fulfill({ json: { now, device: 'device-a', agents, others: [], today: [], devices,
    counts: { needs_answer: 0, working: agents.length, waiting: 0, idle: 0, others: 0 } } }));
}

/** The panel's box, its Send and its files. */
const box = (page: Page, name: string) => page.getByRole('dialog').getByRole('textbox', { name: `Message to ${name}` });
const overflow = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

// ── A hosted session (ADR 0596) ──

function hosted(over: Record<string, unknown> = {}) {
  return {
    id: 'h1', client: 'claude-code-hosted', label: 'Claude Code (hosted)', project: 'shop', workspace: 'default', folder: '/home/alex/code/shop',
    distro: null, model: null, mode: 'agent', title: 'Fix the tax rounding', task: null, state: 'working', turn_at: now - 10,
    started_at: now - 60, ended_at: null, outcome: null, detail: null, last_at: now - 2, sandbox: false,
    notice: 'No sandbox: commands outside your allowlist ask you', attachments: TAKES, prompts: [],
    // A message sent with a picture alone waits for the turn to end.
    queue: [{ id: 'w1', text: '', sent_at: now - 5,
      attachments: [{ id: 'a3', name: 'waiting.png', kind: 'image', mime: 'image/png', size: 2048, width: 64, height: 64 }] }],
    ...over,
  };
}

const record = [
  { kind: 'prompt', id: 'p1', n: 1, at: now - 50, text: 'Why does this fail?', attachments: [
    { id: 'a1', name: 'screen.png', kind: 'image', mime: 'image/png', size: 40960, width: 320, height: 240 },
    { id: 'a2', name: 'trace.txt', kind: 'text', mime: 'text/plain', size: 1200 },
  ] },
  { kind: 'reply', id: 'r2', n: 2, at: now - 40, text: 'The rounding happens twice.' },
];

/** A hosted session on Live, its record and its messages: the first send fails, the second waits for `release`. */
async function mockHosted(page: Page, session: Record<string, unknown>, release: Promise<void>) {
  const posts: Posted[] = [];
  await live(page, [agent({ id: 'h1', name: null, client: 'claude-code-hosted', hosted: true, title: session.title,
    attachments: session.attachments, activity: { kind: 'thinking', label: 'Working', detail: '', since: now - 3, long: false } })]);
  await page.route(/\/api\/agents\/hosted\/h1\/attachments\/[^/]+$/, route => route.fulfill({ contentType: 'image/png', body: PICTURE }));
  await page.route(/\/api\/agents\/hosted(\/[^/]+(\/[^/]+)?)?(\?.*)?$/, async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === '/api/agents/hosted') return route.fulfill({ json: { sessions: [session], max: 4, running: 1, notice: '' } });
    if (path.endsWith('/conversation')) {
      const after = Number(new URL(request.url()).searchParams.get('after') ?? '0');
      return route.fulfill({ json: { session, entries: after ? [] : record, version: 2 } });
    }
    if (path.endsWith('/messages')) {
      const body = request.postDataJSON() as Posted;
      posts.push(body);
      if (posts.length === 1) return route.fulfill({ status: 503, json: { error: 'The session did not answer in time' } });
      if (posts.length === 2) await release;
      return route.fulfill({ json: { message: { id: `m${posts.length}`, text: body.text, sent_at: now, state: 'waiting', attachments: listed(body) } } });
    }
    return route.fulfill({ status: 404, json: { error: 'No such hosted session on this device' } });
  });
  return posts;
}

async function openHosted(page: Page) {
  await page.goto('/agents/#live');
  await page.locator('li[data-agent="h1"]').getByRole('button', { name: 'Conversation' }).click();
  return page.getByRole('dialog', { name: 'Fix the tax rounding' });
}

for (const width of [1280, 390]) {
  test(`at ${width}px: a hosted session's box sends files with Send and Stop and send now, keeps them when a send fails, and shows them`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await base(page, { mode: 'advanced', tutorials: false });
    const release = Promise.withResolvers<void>();
    const posts = await mockHosted(page, hosted(), release.promise);
    const panel = await openHosted(page);
    const trail = panel.getByRole('log', { name: 'Conversation with Fix the tax rounding' });

    // The record's prompt shows its picture, which opens full size, and its file, which downloads from this device.
    const sent = trail.getByRole('article', { name: 'Prompt' }).getByRole('group', { name: 'Attached files' });
    const thumbnail = sent.getByRole('button', { name: 'Open screen.png' });
    await expect(thumbnail.locator('img')).toHaveAttribute('src', '/api/agents/hosted/h1/attachments/a1');
    await expect.poll(() => thumbnail.locator('img').evaluate(img => (img as HTMLImageElement).naturalWidth)).toBe(320);
    const download = sent.getByRole('link', { name: /trace\.txt/ });
    await expect(download).toHaveAttribute('href', '/api/agents/hosted/h1/attachments/a2');
    await expect(download).toHaveAttribute('download', 'trace.txt');
    await thumbnail.click();
    const full = page.getByRole('dialog', { name: 'screen.png' });
    await expect(full.getByRole('img', { name: 'screen.png' })).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(full).toHaveCount(0);
    await expect(panel).toBeVisible();
    // A waiting message shows its files too.
    const waiting = panel.getByRole('list', { name: 'Waiting to be sent' });
    await expect(waiting.getByRole('button', { name: 'Open waiting.png' }).locator('img'))
      .toHaveAttribute('src', '/api/agents/hosted/h1/attachments/a3');
    await expect(waiting).toContainText('Waits for this turn to end');

    // Stop and send now takes files without text.
    const sendNow = panel.getByRole('button', { name: 'Stop and send now' });
    await expect(sendNow).toBeDisabled();
    await attach(page, [image('photo.png', 400, 300), text('notes.md', '# Rounding\nTwice', 'text/markdown')]);
    await expect(chips(page)).toHaveCount(2);
    await expect(panel.getByRole('img', { name: 'photo.jpg' })).toBeVisible();
    await expect(sendNow).toBeEnabled();

    // A failed send keeps the files in the box.
    await sendNow.click();
    await expect(page.getByText('Not sent')).toBeVisible();
    await expect(page.getByText('The session did not answer in time')).toBeVisible();
    await expect(chips(page)).toHaveCount(2);
    expect(named(posts[0])).toEqual({ text: '', now: true,
      attachments: [{ name: 'photo.jpg', mime: 'image/jpeg' }, { name: 'notes.md', mime: 'text/markdown' }] });
    expect(Buffer.from(posts[0].attachments![1].data, 'base64').toString()).toBe('# Rounding\nTwice');

    // While the next one is on its way the person adds a file and types: those stay once it went.
    // (From the keyboard: the failure's toast lies over the button, and stays while the pointer rests on it.)
    await sendNow.press('Enter');
    await expect.poll(() => posts.length).toBe(2);
    await attach(page, [text('later.txt', 'then this')]);
    await box(page, 'Claude Code').fill('And check the docs');
    await expect(chips(page)).toHaveCount(3);
    release.resolve();
    await expect(chips(page)).toHaveCount(1);
    await expect(chips(page)).toContainText('later.txt');
    await expect(box(page, 'Claude Code')).toHaveValue('And check the docs');
    expect(named(posts[1])).toEqual(named(posts[0]));

    // Send carries what is left, and the box empties.
    await panel.getByRole('button', { name: 'Send', exact: true }).click();
    await expect.poll(() => posts.length).toBe(3);
    expect(named(posts[2])).toEqual({ text: 'And check the docs', now: false, attachments: [{ name: 'later.txt', mime: 'text/plain' }] });
    await expect(box(page, 'Claude Code')).toHaveValue('');
    await expect(page.getByRole('list', { name: 'Attachments' })).toHaveCount(0);
    expect(await overflow(page)).toBeLessThanOrEqual(1);
  });
}

test("a hosted session whose client takes no images refuses one with its reason and sends the rest", async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const note = 'Cursor CLI takes no images here: send text or documents instead';
  const release = Promise.withResolvers<void>();
  release.resolve();
  const posts = await mockHosted(page, hosted({ client: 'cursor-hosted', label: 'Cursor CLI (hosted)', queue: [],
    attachments: { ...TAKES, images: false, note } }), release.promise);
  const panel = await openHosted(page);
  await attach(page, [image('photo.png', 100, 100), text('todo.txt', 'pack')]);
  await expect(page.getByText("Can't attach photo.png")).toBeVisible();
  await expect(page.getByText(note)).toBeVisible();
  await expect(chips(page)).toHaveCount(1);
  await expect(chips(page)).toContainText('todo.txt');
  await panel.getByRole('button', { name: 'Send', exact: true }).click();
  await expect.poll(() => posts.length).toBe(1);
  expect(named(posts[0])).toEqual({ text: '', now: false, attachments: [{ name: 'todo.txt', mime: 'text/plain' }] });
});

// ── A session started in a terminal on this device (ADR 0601) ──

/** w1 takes files; c1 is a Cursor window none of whose conversations has called Istaryo, which takes none. */
async function mockTerminal(page: Page) {
  const posts: { path: string; body: Posted }[] = [];
  const stored: object[] = [];
  await live(page, [agent({ id: 'w1' }), agent({ id: 'c1', name: 'quill', client: 'cursor', attachments: null })]);
  await page.route(/\/api\/agents\/w1\/conversation/, route => route.fulfill({ json: { client: 'claude',
    entries: [{ kind: 'prompt', id: '0:p', at: now - 300, text: 'Fix the tax rounding' }],
    start: 0, next: 100, size: 100, more_before: false, messages: stored, transcript: true } }));
  await page.route(/\/api\/agents\/c1\/conversation/, route => route.fulfill({ json: { client: 'cursor', entries: [], start: 0, next: 0,
    size: 0, more_before: false, messages: [], transcript: true } }));
  await page.route(/\/api\/agents\/w1\/attachments\/[^/]+$/, route => route.fulfill({ contentType: 'image/png', body: PICTURE }));
  await page.route(/\/api\/agents\/[^/]+\/messages$/, route => {
    const request = route.request();
    if (request.method() !== 'POST') return route.fulfill({ json: { messages: stored } });
    const body = request.postDataJSON() as Posted;
    posts.push({ path: new URL(request.url()).pathname, body });
    const message = { id: `m${posts.length}`, text: body.text, sent_at: now, state: 'waiting', via: null, delivered_at: null, note: null,
      task: null, attachments: listed(body) };
    stored.push(message);
    return route.fulfill({ json: { message } });
  });
  return posts;
}

const openLocal = async (page: Page, id: string, name: string) => {
  await page.locator(`li[data-agent="${id}"]`).getByRole('button', { name: 'Conversation' }).click();
  return page.getByRole('dialog', { name });
};

test("a terminal session's box sends files without text, shows them from this device, also after a reload", async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const posts = await mockTerminal(page);
  await page.goto('/agents/#live');
  let panel = await openLocal(page, 'w1', 'grimforge');
  const send = panel.getByRole('button', { name: 'Send', exact: true });
  await expect(send).toBeDisabled();
  await attach(page, [image('photo.png', 400, 300), text('notes.md', '# Rounding', 'text/markdown')]);
  await expect(chips(page)).toHaveCount(2);
  await expect(send).toBeEnabled();
  await send.click();
  await expect.poll(() => posts.length).toBe(1);
  expect(posts[0].path).toBe('/api/agents/w1/messages');
  expect(named(posts[0].body)).toEqual({ text: '', attachments: [{ name: 'photo.jpg', mime: 'image/jpeg' }, { name: 'notes.md', mime: 'text/markdown' }] });
  await expect(page.getByRole('list', { name: 'Attachments' })).toHaveCount(0);

  const shows = async () => {
    const files = panel.getByRole('article', { name: 'Your message' }).getByRole('group', { name: 'Attached files' });
    await expect(files.getByRole('button', { name: 'Open photo.jpg' }).locator('img')).toHaveAttribute('src', '/api/agents/w1/attachments/f1');
    await expect(files.getByRole('link', { name: /notes\.md/ })).toHaveAttribute('href', '/api/agents/w1/attachments/f2');
  };
  await shows();
  await page.reload();
  panel = await openLocal(page, 'w1', 'grimforge');
  await shows();
});

test('a terminal session that cannot open files refuses them at the Attach button and on a drop, and says why', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const posts = await mockTerminal(page);
  await page.goto('/agents/#live');
  const panel = await openLocal(page, 'c1', 'quill');
  const why = /^quill can't open files sent from here, so send it text only\. .*a Cursor conversation that has not called Istaryo yet/;
  await panel.getByRole('button', { name: 'Attach files' }).click();
  await expect(page.getByText("Can't attach files")).toBeVisible();
  await expect(page.getByText(why)).toBeVisible();
  const dropped = await transfer(page, [text('plan.md', 'the plan')]);
  const trail = panel.getByRole('log', { name: 'Conversation with quill' });
  await trail.dispatchEvent('dragenter', { dataTransfer: dropped });
  await trail.dispatchEvent('dragover', { dataTransfer: dropped });
  await trail.dispatchEvent('drop', { dataTransfer: dropped });
  await expect(page.getByText("Can't attach files")).toHaveCount(2);
  await expect(page.getByRole('list', { name: 'Attachments' })).toHaveCount(0);
  // Text still goes.
  await box(page, 'quill').fill('Only words, then');
  await box(page, 'quill').press('Enter');
  await expect.poll(() => posts.map(p => p.path)).toEqual(['/api/agents/c1/messages']);
  expect(posts[0].body).toEqual({ text: 'Only words, then' });
});

test.describe('on a touch screen', () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 390, height: 844 } });

  test("the Attach button and a chip's remove button are 44 px targets with their names", async ({ page }) => {
    await base(page, { mode: 'advanced', tutorials: false });
    await mockTerminal(page);
    await page.goto('/agents/#live');
    const panel = await openLocal(page, 'w1', 'grimforge');
    await attach(page, [text('notes.md', '# Rounding', 'text/markdown')]);
    for (const button of [panel.getByRole('button', { name: 'Attach files' }), panel.getByRole('button', { name: 'Remove notes.md' })]) {
      const size = (await button.boundingBox())!;
      expect(Math.min(size.width, size.height)).toBeGreaterThanOrEqual(44);
    }
    expect(await overflow(page)).toBeLessThanOrEqual(1);
  });
});

// ── A paired device's agents (ADRs 0251, 0530, 0596) ──

test("a paired device's agents take files as a prompt or a message, show sent ones by name, kind and size, and an earlier release refuses them", async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const forge = agent({ id: 'h9', name: 'forge', client: 'cursor-hosted', hosted: true, title: 'Land the retry', directory: '/home/hunter/code/shop',
    activity: { kind: 'thinking', label: 'Working', detail: '', since: now - 20, long: false } });
  const anvil = agent({ id: 'r3', name: 'anvil', directory: '/home/hunter/code/shop' });
  const tinker = agent({ id: 'r5', name: 'tinker', directory: '/home/hunter/code/site' });
  await live(page, [], [device({ agents: [forge, anvil] }),
    device({ fingerprint: 'eeeeeeee', name: 'attic', attachments: false, agents: [tinker] })]);
  const earlier = { id: 'm0', text: 'From device-a: Look at this', sent_at: now - 100, state: 'delivered', via: 'tool', delivered_at: now - 90,
    note: null, task: null, attachments: [{ id: 'f9', name: 'trace.png', kind: 'image', mime: 'image/png', size: 4096, width: 64, height: 64 },
      { id: 'f8', name: 'run.log', kind: 'text', mime: 'text/plain', size: 1200 }] };
  // What r3's device lists of the person's messages to it, those sent from here included.
  const told: object[] = [earlier];
  await page.route(/\/api\/agents\/remote\/[^/]+\/[^/]+\/conversation/, route => route.fulfill({ json: { client: 'claude', entries: [],
    start: 0, next: 0, size: 0, more_before: false, messages: route.request().url().includes('/r3/') ? told : [], transcript: true } }));
  const actions: { path: string; body: Posted }[] = [];
  await page.route(/\/api\/agents\/remote\/[^/]+\/[^/]+\/actions\/[^/]+$/, route => {
    const path = new URL(route.request().url()).pathname;
    const body = route.request().postDataJSON() as Posted;
    actions.push({ path, body });
    if (path.endsWith('/prompt')) return route.fulfill({ json: { prompt: { id: 'p1', text: `From device-a: ${body.text}`, sent_at: now, state: 'waiting' } } });
    const message = { id: 'm1', text: `From device-a: ${body.text}`, sent_at: now, state: 'waiting', via: null,
      delivered_at: null, note: null, task: null, attachments: listed(body) };
    told.push(message);
    return route.fulfill({ json: { message } });
  });
  await page.goto('/agents/#live');

  // Files sent to another device's agent show by name, kind and size: that device keeps them.
  let panel = await openLocal(page, 'r3', 'anvil');
  const files = panel.getByRole('article', { name: 'Your message' }).first().getByRole('group', { name: 'Attached files' });
  await expect(files.getByRole('listitem')).toHaveText([/trace\.png\s*Image · 4 KB/, /run\.log\s*Text file · 1 KB/]);
  await expect(files.getByRole('link')).toHaveCount(0);
  await expect(files.getByRole('button')).toHaveCount(0);
  await attach(page, [image('photo.png', 200, 100), text('notes.md', '# Retry', 'text/markdown')]);
  await expect(chips(page)).toHaveCount(2);
  await expect(panel.getByRole('img', { name: 'photo.jpg' })).toBeVisible();
  await box(page, 'anvil').fill('See these');
  await box(page, 'anvil').press('Enter');
  await expect(page.getByText('Sent to anvil as a message')).toBeVisible();
  await expect(page.getByRole('list', { name: 'Attachments' })).toHaveCount(0);
  await expect(panel.getByRole('article', { name: 'Your message' }).last().getByRole('group', { name: 'Attached files' }))
    .toContainText('notes.md');
  await page.keyboard.press('Escape');

  // A hosted session there takes them with a prompt, also without text.
  panel = await openLocal(page, 'h9', 'forge');
  await attach(page, [text('plan.md', 'the plan')]);
  await panel.getByRole('button', { name: 'Send', exact: true }).click();
  await expect(page.getByText('Sent to forge as a prompt')).toBeVisible();
  expect(actions.map(({ path, body }) => ({ path, body: named(body) }))).toEqual([
    { path: '/api/agents/remote/bbbbbbbb/r3/actions/message', body: { text: 'See these',
      attachments: [{ name: 'photo.jpg', mime: 'image/jpeg' }, { name: 'notes.md', mime: 'text/markdown' }] } },
    { path: '/api/agents/remote/bbbbbbbb/h9/actions/prompt', body: { text: '', attachments: [{ name: 'plan.md', mime: 'text/plain' }] } },
  ]);
  await page.keyboard.press('Escape');

  // A device of an earlier release would drop them: its box refuses them before anything is sent.
  panel = await openLocal(page, 'r5', 'tinker');
  await panel.getByRole('button', { name: 'Attach files' }).click();
  await expect(page.getByText('attic runs an earlier Istaryo, which takes no files with a message. Update it to send them.')).toBeVisible();
  await expect(page.getByRole('list', { name: 'Attachments' })).toHaveCount(0);
  expect(actions).toHaveLength(2);
});
