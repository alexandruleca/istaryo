import { expect, test, type Page } from '@playwright/test';
import { dictation, expectPageFrame, expectTouchTargets, rendersWhileTyping, spoken } from './satellite-fixtures';
import { attach, bytes, chips, imageSize, png } from './attachment-fixtures';
import { ended, openedTurns, reply, settled, toolStep, withText } from '../src/app/satellite/ask-turns';
import { wholeSentences } from '../src/app/satellite/sentences';

// The phone's Ask page, answered by a mocked loopback host (T-w8s8s); its Notes are satellite-notes.spec.ts's.
test.use({ viewport: { width: 360, height: 740 } });

type Reply = unknown | ((body: Record<string, unknown>) => unknown);

async function phone(page: Page, replies: Record<string, Reply>, chat: (string[] | Promise<string[]>)[] = [], opened = '') {
  const asked: [string, Record<string, unknown>][] = [];
  const data: Record<string, unknown> = {
    status: { pairs: [{ name: 'Laptop', workspace: 'team' }], pairing: {} }, board: [], needs: [], live: [],
  };
  await page.route('**/api/**', async route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    expect(req.headers()['x-imprint-dashboard']).toBe('unlock');
    const body = req.postDataJSON() ?? {};
    if (path === '/api/satellite/chat') {
      asked.push(['chat', body]);
      const lines = await chat.shift() ?? [];
      return route.fulfill({ contentType: 'application/x-ndjson', body: lines.map(l => l + '\n').join('') });
    }
    const op = path.split('/').pop()!;
    if (path.includes('/ask/')) {
      asked.push([op, body]);
      const reply = replies[op];
      return route.fulfill({ json: typeof reply === 'function' ? reply(body) : reply ?? (op === 'chats' ? { home: [], phone: [] } : null) });
    }
    await route.fulfill({ json: data[op] ?? {} });
  });
  await page.goto('/satellite/#dashboard=unlock' + opened);
  if (opened) return asked;
  await page.getByRole('button', { name: 'Ask', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Ask' })).toBeVisible();
  return asked;
}

const event = (value: object) => JSON.stringify(value);
const kept = { type: 'chat', where: 'home', id: 'c-new', device: 'fp', device_name: 'Laptop', title: 'When is the launch?' };

test('chat streams the laptop reply, and a spoken question goes to the same chat and is answered aloud', async ({ page }) => {
  const asked = await phone(page, { home: { device: 'Laptop', cloud: null, keeps: true } }, [
    [event({ type: 'source', device: 'Laptop' }), event(kept), event({ type: 'status', text: 'Searching your memory…' }),
      event({ type: 'token', text: 'The launch ' }), event({ type: 'token', text: 'is **Friday**.' })],
    [event({ type: 'source', device: 'Laptop' }), event({ type: 'token', text: 'Pack the [tickets](https://x.org). ' }),
      event({ type: 'token', text: 'And a pick' }), event({ type: 'token', text: 'axe.' })],
  ]);
  await expect(page.getByText('Answers come from Laptop, which keeps your chats.')).toBeVisible();
  await page.getByLabel('Message', { exact: true }).fill('When is the launch?');
  await page.getByRole('button', { name: 'Send' }).click();
  // The reply is Markdown, as in desktop Chat (T-hh9tz).
  await expect(page.getByText('The launch is Friday.')).toBeVisible();
  await expect(page.getByRole('article', { name: "Istaryo's reply" }).getByText('Friday', { exact: true })).toHaveJSProperty('tagName', 'STRONG');
  await expect(page.getByText('From Laptop', { exact: true })).toBeVisible();

  const echo = spoken(page);
  await page.getByLabel('Message', { exact: true }).fill('A draft I did not send');
  await page.getByRole('button', { name: 'Talk' }).click();
  await expect(echo.panel.getByRole('status')).toHaveText('Listening');
  // The words show as they come, and then the question takes their place.
  await echo.tell({ words: 'What should I' });
  await expect(page.getByText('What should I', { exact: true })).toBeVisible();
  const question = await echo.ask('What should I pack?');
  await expect(page.getByText('What should I', { exact: true })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'tickets' })).toHaveAttribute('href', 'https://x.org');
  // Each sentence is read as soon as it is whole, without its Markdown.
  await expect.poll(() => echo.said).toEqual([
    { number: question, text: expect.stringMatching(/^Pack the tickets\.\s*$/), last: false }, { number: question, text: 'And a pickaxe.', last: true },
  ]);
  await echo.tell({ state: 'speaking' });
  await expect(echo.panel.getByRole('status')).toHaveText('Tap to stop');
  await echo.panel.getByRole('button', { name: 'Stop Echo' }).click();
  await echo.tell({ state: 'listening' });
  await echo.panel.getByRole('button', { name: 'End the conversation' }).click();
  await expect(echo.panel).toHaveCount(0);
  await expect.poll(() => echo.asked).toEqual(['talk start', 'talk tap', 'talk end']);
  // The spoken question took the draft's place, so a later Send does not post it again (T-w81en).
  await expect(page.getByLabel('Message', { exact: true })).toHaveValue('');
  expect(asked.filter(([op]) => op === 'chat')).toEqual([
    ['chat', { message: 'When is the launch?' }],
    ['chat', { message: 'What should I pack?', chat: { where: 'home', id: 'c-new', device: 'fp' } }],
  ]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360);
});

test("the floating button's Talk listens at once and only once; its Ask does not listen", async ({ page }) => {
  const echo = spoken(page);
  const asked = await phone(page, { home: { device: 'Laptop', cloud: null, keeps: true } },
    [[event({ type: 'source', device: 'Laptop' }), event({ type: 'token', text: 'The tickets.' })]], '&open=page:talk');
  await expect(echo.panel).toBeVisible();
  const question = await echo.ask('What should I pack?');
  await expect(page.getByText('The tickets.')).toBeVisible();
  await expect.poll(() => echo.answer(question)).toBe('The tickets.');
  expect(asked.filter(([op]) => op === 'chat')).toEqual([['chat', { message: 'What should I pack?' }]]);
  expect(page.url()).not.toContain('open=');
  // Leaving Ask closes the microphone. Coming back, or opening it from the button while a meeting is recorded, waits for a tap on Talk.
  await page.getByRole('button', { name: 'Back', exact: true }).click();
  await expect.poll(() => echo.asked).toEqual(['talk start', 'talk end']);
  await page.getByRole('button', { name: 'Home', exact: true }).click();
  await page.getByRole('button', { name: 'Ask', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Talk' })).toBeEnabled();
  await page.evaluate(() => { window.location.hash = 'open=page:ask'; });
  await expect(page.getByRole('button', { name: 'Back', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Talk' })).toBeEnabled();
  expect(echo.asked).toHaveLength(2);
});

test("what Echo did with the lights shows in the chat and is read aloud, and Chat is not asked", async ({ page }) => {
  const echo = spoken(page);
  const asked = await phone(page, { home: { device: null, cloud: null } }, [], '&open=page:talk');
  await expect(echo.panel).toBeVisible();
  const question = await echo.ask('turn off the kitchen lights', 'Kitchen lights are off.');
  const reply = page.getByRole('article', { name: "Istaryo's reply" });
  await expect(reply.getByText('Kitchen lights are off.')).toBeVisible();
  await expect(reply.getByText('Done on this device, not kept in the chat')).toBeVisible();
  await expect(page.getByText('turn off the kitchen lights')).toBeVisible();
  await expect.poll(() => echo.said).toEqual([{ number: question, text: 'Kitchen lights are off.', last: true }]);
  expect(asked.filter(([op]) => op === 'chat')).toEqual([]);
});

test('speaking over an answer stops it, and the next question is asked once the stopped reply has settled', async ({ page }) => {
  let late: (lines: string[]) => void = () => {};
  const echo = spoken(page);
  const asked = await phone(page, { home: { device: 'Laptop', cloud: null, keeps: true } }, [
    new Promise<string[]>(resolve => { late = resolve; }),
    [event({ type: 'source', device: 'Laptop' }), event({ type: 'token', text: 'Nine doors.' })],
  ], '&open=page:talk');
  await expect(echo.panel).toBeVisible();
  const first = await echo.ask('Tell me about the mine');
  await expect(echo.panel.getByRole('status')).toHaveText('Thinking');
  await expect.poll(() => asked.filter(([op]) => op === 'chat').length).toBe(1);
  await echo.tell({ state: 'interrupted' });
  await expect(echo.panel.getByRole('status')).toHaveText('Listening');
  const second = await echo.ask('No, only the doors');
  late([event({ type: 'token', text: 'The mine is old.' })]);
  await expect(page.getByText('Nine doors.')).toBeVisible();
  await expect.poll(() => echo.answer(second)).toBe('Nine doors.');
  expect(echo.answer(first)).toBe('');
  await expect(page.getByText('The mine is old.')).toHaveCount(0);
  expect(asked.filter(([op]) => op === 'chat').map(([, body]) => body.message)).toEqual(['Tell me about the mine', 'No, only the doors']);
});

test('a conversation can be muted, left for typing with its draft, rests, and says why it ended', async ({ page }) => {
  await phone(page, { home: { device: 'Laptop', cloud: null, keeps: true } });
  const echo = spoken(page);
  const box = page.getByLabel('Message', { exact: true });
  const state = echo.panel.getByRole('status');
  await box.fill('A draft');
  await page.getByRole('button', { name: 'Talk' }).click();
  await expect(box).toBeHidden();
  await echo.panel.getByRole('button', { name: 'Mute the microphone' }).click();
  await expect(state).toHaveText('Microphone off');
  await echo.panel.getByRole('button', { name: 'Mute the microphone' }).click();
  await expect(state).toHaveText('Listening');
  await echo.panel.getByRole('button', { name: 'Type instead' }).click();
  await expect(box).toBeFocused();
  await expect(box).toHaveValue('A draft');

  await page.getByRole('button', { name: 'Talk' }).click();
  await echo.tell({ state: 'resting' });
  await expect(state).toHaveText('Tap to go on');
  await echo.panel.getByRole('button', { name: 'Echo', exact: true }).click();
  // Another conversation's end is not this one's.
  await echo.tell({ ended: true, error: 'Not mine.' }, 'older');
  await expect(echo.panel).toBeVisible();
  await echo.tell({ ended: true, error: 'The microphone is in use.' });
  await expect(page.getByText('The microphone is in use.')).toBeVisible();
  await expect(box).toHaveValue('A draft');
  await expect(page.getByText('Not mine.')).toHaveCount(0);
  await expect.poll(() => echo.asked).toEqual(['talk start', 'talk mute', 'talk unmute', 'talk end', 'talk start', 'talk tap', 'talk end']);
});

for (const [width, height, side] of [[360, 740, 'above'], [800, 1280, 'beside'], [1280, 800, 'beside']] as const) {
  test(`Echo stands ${side} the turns while it talks, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    const echo = spoken(page);
    await phone(page, { home: { device: 'Laptop', cloud: null, keeps: true } }, [[event({ type: 'source', device: 'Laptop' }),
      event({ type: 'token', text: Array.from({ length: 60 }, (_, i) => `Door ${i + 1}.`).join('\n\n') })]], '&open=page:talk');
    await expect(echo.panel).toBeVisible();
    await echo.ask('Name every door');
    // The latest line stays in view beside Echo, and the page itself does not scroll.
    await expect(page.getByText('Door 60.', { exact: true })).toBeInViewport();
    const panel = (await echo.panel.boundingBox())!, line = (await page.getByText('Door 60.', { exact: true }).boundingBox())!;
    if (side === 'above') expect(line.y).toBeGreaterThanOrEqual(panel.y + panel.height);
    else expect(line.x + line.width).toBeLessThanOrEqual(panel.x);
    expect(panel.x + panel.width).toBeLessThanOrEqual(width);
    expect(await page.evaluate(() => { const el = document.scrollingElement!; return [el.scrollWidth - el.clientWidth, el.scrollHeight - el.clientHeight]; })).toEqual([0, 0]);
    await expectTouchTargets(echo.panel);
    // Echo is drawn as large as the panel lets it, not in a canvas's own 300 by 150.
    const drawn = (await echo.panel.locator('canvas').boundingBox())!, button = (await echo.panel.getByRole('button', { name: /Echo/ }).boundingBox())!;
    expect([Math.round(drawn.width), Math.round(drawn.height)]).toEqual([Math.round(button.width), Math.round(button.height)]);
  });
}

test('an answer is read by whole sentences, and code, links and list numbers stay whole', () => {
  const cut = (text: string, from = 0) => text.slice(from, wholeSentences(text, from));
  expect(cut('The launch is Friday')).toBe('');
  expect(cut('The launch is Friday. Pack')).toBe('The launch is Friday. ');
  expect(cut('One. Two! Three')).toBe('One. Two! ');
  expect(cut('One. Two! Three? Four', 5)).toBe('Two! Three? ');
  expect(cut('It is 3.5 metres')).toBe('');
  expect(cut('1. Pickaxe')).toBe('');
  expect(cut('See [the plan. It')).toBe('');
  expect(cut('```\nrun it. now\n')).toBe('');
});

for (const width of [320, 360]) {
  test(`dictation fills Ask's box beside Talk and is sent only by Send, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 740 });
    const asked = await phone(page, { home: { device: 'Laptop', cloud: null, keeps: true } },
      [[event({ type: 'source', device: 'Laptop' }), event({ type: 'token', text: 'The tickets.' })]]);
    const box = page.getByLabel('Message', { exact: true });
    const host = dictation(page, dialog => dialog.accept('{"error":"Stop dictation before you talk to Echo."}'));
    await page.getByRole('button', { name: 'Start dictation' }).click();
    await host.listening();
    await host.say('What should I pack');
    await host.say('for Friday?');
    await expect(box).toHaveValue('What should I pack for Friday?');
    await expect(page.getByRole('button', { name: 'Send message' })).toBeDisabled();
    // Nothing in the row is pushed out of the box or under its touch size.
    for (const name of ['Add', 'Attach files', 'Talk', 'Stop dictation', 'Send message']) {
      const at = (await page.getByRole('button', { name, exact: true }).boundingBox())!;
      expect(at.x, name).toBeGreaterThanOrEqual(0);
      expect(at.x + at.width, name).toBeLessThanOrEqual(width);
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    // Talk needs the same microphone: Ranyar refuses it, and the draft stays.
    await page.getByRole('button', { name: 'Talk' }).click();
    await expect(page.getByText('Stop dictation before you talk to Echo.')).toBeVisible();
    await page.getByRole('button', { name: 'Stop dictation' }).click();
    expect(host.stopped).toEqual(host.started);
    await host.end();
    await expect(box).toHaveValue('What should I pack for Friday?');
    expect(asked.filter(([op]) => op === 'chat')).toEqual([]);
    await page.getByRole('button', { name: 'Send message' }).click();
    await expect(page.getByText('The tickets.')).toBeVisible();
    expect(asked.filter(([op]) => op === 'chat')).toEqual([['chat', { message: 'What should I pack for Friday?' }]]);
    // What ends it by itself is said in a toast: the box has no room for it.
    await page.getByRole('button', { name: 'Start dictation' }).click();
    await host.end('Stop the recording before dictating.');
    await expect(page.getByText('Stop the recording before dictating.')).toBeVisible();
    await page.getByRole('button', { name: 'Start dictation' }).click();
    await page.evaluate(() => { document.querySelector('textarea')!.closest<HTMLElement>('form')!.hidden = true; });
    await expect.poll(() => host.stopped.length).toBe(2);
  });
}

test('typing a question renders the box alone, not the conversation above it (T-w81en)', async ({ page }) => {
  await phone(page, { home: { device: 'Laptop', cloud: null, keeps: true } }, [
    [event({ type: 'source', device: 'Laptop' }), event(kept), event({ type: 'token', text: 'The launch is **Friday**.' })],
  ]);
  const box = page.getByLabel('Message', { exact: true });
  await box.fill('When is the launch?');
  await page.getByRole('button', { name: 'Send' }).click();
  // The box empties once the question goes, as before.
  await expect(box).toHaveValue('');
  const reply = page.getByRole('article', { name: "Istaryo's reply" }).getByText('Friday', { exact: true });
  await expect(reply).toBeVisible();
  // The reply has ended and the chat is kept: nothing else changes the page now.
  await expect(page.getByRole('button', { name: 'Stop' })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'When is the launch?', level: 1 })).toBeVisible();
  expect(await rendersWhileTyping(reply, box, 'And who comes along?')).toBe(false);
});

// Files and images go with a question (T-k6p3k), in the shape desktop Chat posts.
const photo = { name: 'photo.png', mimeType: 'image/png', buffer: png(3000, 2000, [200, 120, 60, 255]) };
const notes = { name: 'notes.txt', mimeType: 'text/plain', buffer: Buffer.from('Pack the tickets') };

test('a question carries files, its turn shows them, and Retry sends them again', async ({ page }) => {
  const asked = await phone(page, { home: { device: 'Laptop', cloud: null, keeps: true } }, [
    [event({ type: 'source', device: 'Laptop' }), event(kept), event({ type: 'error', error: 'Laptop could not answer: busy' })],
    [event({ type: 'source', device: 'Laptop' }), event({ type: 'token', text: 'A photo and your packing note.' })],
  ]);
  await attach(page, [photo, notes]);
  await expect(page.getByRole('img', { name: 'photo.jpg' })).toBeVisible();
  await expect(chips(page)).toHaveCount(2);
  // Files alone are a question.
  const send = page.getByRole('button', { name: 'Send' });
  await expect(send).toBeEnabled();
  await send.click();
  await expect(page.getByRole('alert').filter({ hasText: 'The reply failed' })).toContainText('Laptop could not answer: busy');
  await expect(page.getByRole('list', { name: 'Attachments' })).toHaveCount(0);
  // The images just sent show from their own data; the phone has no address for the others.
  const files = page.getByRole('group', { name: 'Attached files' });
  await expect(files.getByRole('button', { name: 'Open photo.jpg' }).locator('img')).toHaveAttribute('src', /^data:image\/jpeg;base64,/);
  await expect(files.getByText('notes.txt')).toBeVisible();
  await expect(files.getByRole('link')).toHaveCount(0);
  await page.getByRole('button', { name: 'Retry' }).click();
  await expect(page.getByText('A photo and your packing note.')).toBeVisible();
  const bodies = asked.filter(([op]) => op === 'chat').map(([, body]) => body);
  expect(bodies).toHaveLength(2);
  const sent = bodies[0].attachments as { name: string; mime: string; data: string }[];
  expect(sent.map(({ name, mime }) => [name, mime])).toEqual([['photo.jpg', 'image/jpeg'], ['notes.txt', 'text/plain']]);
  expect(imageSize(bytes(sent[0]))).toEqual({ type: 'jpeg', width: 1568, height: 1045 });
  expect(bytes(sent[1]).toString()).toBe('Pack the tickets');
  expect(bodies[0]).toEqual({ message: '', attachments: sent });
  expect(bodies[1]).toEqual({ message: '', chat: { where: 'home', id: 'c-new', device: 'fp' }, retry: true, attachments: sent });
});

test('typing beside a file chip renders the box alone, not the conversation (T-w81en)', async ({ page }) => {
  await phone(page, { home: { device: 'Laptop', cloud: null, keeps: true } }, [
    [event({ type: 'source', device: 'Laptop' }), event(kept), event({ type: 'token', text: 'The launch is **Friday**.' })],
  ]);
  const box = page.getByLabel('Message', { exact: true });
  await box.fill('When is the launch?');
  await page.getByRole('button', { name: 'Send' }).click();
  const reply = page.getByRole('article', { name: "Istaryo's reply" }).getByText('Friday', { exact: true });
  await expect(reply).toBeVisible();
  await expect(page.getByRole('heading', { name: 'When is the launch?', level: 1 })).toBeVisible();
  await attach(page, [notes, photo]);
  await expect(page.getByRole('img', { name: 'photo.jpg' })).toBeVisible();
  expect(await rendersWhileTyping(reply, box, 'What do these say?')).toBe(false);
  await expect(chips(page)).toHaveCount(2);
});

test('an opened chat names the files its questions carried', async ({ page }) => {
  await page.setViewportSize({ width: 412, height: 915 });
  const today = Math.floor(Date.now() / 1000);
  await phone(page, {
    home: { device: 'Laptop', cloud: null, keeps: true },
    chats: { device: 'Laptop', home: [{ id: 'c-scan', title: 'The scan', updated_at: today, kind: 'chat', device: 'fp' }], phone: [] },
    'chat-open': { where: 'home', id: 'c-scan', title: 'The scan', messages: [
      { role: 'user', content: 'What does this say?', attachments: [
        { name: 'scan.png', kind: 'image', mime: 'image/png', size: 52_000 }, { name: 'plan.pdf', kind: 'document', mime: 'application/pdf', size: 1024 }] },
      { role: 'assistant', content: 'It is the venue contract.', source: 'From Laptop' }] },
  });
  await page.getByRole('button', { name: 'The scan' }).click();
  await expect(page.getByText('It is the venue contract.')).toBeVisible();
  const files = page.getByRole('group', { name: 'Attached files' });
  await expect(files.getByRole('listitem')).toHaveCount(2);
  await expect(files).toContainText('scan.png');
  await expect(files).toContainText('51 KB');
  await expect(files).toContainText('plan.pdf');
  await expect(files.getByRole('button')).toHaveCount(0);
  await expect(files.getByRole('link')).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(412);
});

test('a server of the person\'s own answers first, with what a laptop finds, until they turn that off', async ({ page }) => {
  const cloud = { kind: 'server', title: 'Your server', model: 'local-model', host: '10.0.0.7', key: true, first: true, private: true };
  const asked = await phone(page, {
    home: () => ({ device: 'Laptop', cloud, keeps: true }),
    'cloud-first': (body: Record<string, unknown>) => { cloud.first = body.on as boolean; return cloud; },
  }, [[event({ type: 'chat', where: 'phone', id: 'p1', title: 'Launch' }), event({ type: 'status', text: 'Looking in your memory on Laptop…' }),
    event({ type: 'source', cloud: 'Your server', memory: 'Laptop' }), event({ type: 'token', text: 'On Friday.' })]]);
  await expect(page.getByText('Your server answers, with what Laptop finds in your memory. The chat is kept on this phone.')).toBeVisible();
  await page.getByText('Chat without a laptop').click();
  const first = page.getByRole('checkbox', { name: 'Answer first, with my memory' });
  await expect(first).toBeChecked();
  await expect(page.getByText('what it finds goes to 10.0.0.7')).toBeVisible();
  await expect(page.getByText('is outside your own network')).toHaveCount(0);
  cloud.private = false;
  await first.click();
  await expect(page.getByText('10.0.0.7 is outside your own network. Turn this on only if your memories may go there.')).toBeVisible();
  await expect(page.getByText('Answers come from Laptop, which keeps your chats.')).toBeVisible();
  await first.click();
  await expect(first).toBeChecked();
  expect(asked.filter(([op]) => op === 'cloud-first')).toEqual([['cloud-first', { on: false }], ['cloud-first', { on: true }]]);
  await page.getByLabel('Message', { exact: true }).fill('When do we launch?');
  await page.getByRole('button', { name: 'Send' }).click();
  await expect(page.getByText('On Friday.')).toBeVisible();
  await expect(page.getByText('From Your server, with your memory on Laptop')).toBeVisible();
});

test('without a laptop the phone keeps a cloud key and shows a refusal', async ({ page }) => {
  let cloud: unknown = null;
  const asked = await phone(page, {
    home: () => ({ device: null, cloud, keeps: false }),
    'cloud-save': (body: Record<string, unknown>) => (cloud = { kind: body.kind, title: 'OpenAI', model: body.model, host: 'api.openai.com', key: true }),
  }, [[event({ type: 'chat', where: 'phone', id: 'p1', title: 'Hello' }), event({ type: 'source', cloud: 'OpenAI' }),
    event({ type: 'notice', text: 'No laptop is reachable: OpenAI answers without your memory.' }),
    event({ type: 'error', error: 'The provider refused the key. Check it in Chat without a laptop.' })]]);
  await expect(page.getByText('No laptop is reachable. Open Istaryo on your laptop, or add a cloud key below.')).toBeVisible();
  await page.getByText('Chat without a laptop').click();
  await page.getByLabel('Provider').selectOption('openai');
  await page.getByLabel('Model').fill('gpt-x');
  await expect(page.getByLabel('Key')).toHaveAttribute('type', 'password');
  await page.getByLabel('Key').fill('sk-fake');
  await page.getByRole('button', { name: 'Save connection' }).click();
  await expect(page.getByText('OpenAI · gpt-x · key saved')).toBeVisible();
  await expect(page.getByText('No laptop is reachable. OpenAI answers without your memory, and the chat is kept on this phone.')).toBeVisible();
  await page.getByLabel('Message', { exact: true }).fill('Hello');
  await page.getByRole('button', { name: 'Send' }).click();
  await expect(page.getByRole('alert').filter({ hasText: 'The reply failed' }))
    .toContainText('The provider refused the key. Check it in Chat without a laptop.');
  await expect(page.getByText('From OpenAI, without your memory')).toBeVisible();
  expect(asked.filter(([op]) => op === 'cloud-save')).toEqual([['cloud-save', { model: 'gpt-x', key: 'sk-fake', kind: 'openai' }]]);
});

test('search shows an older laptop\'s text, or the exact local matches and why', async ({ page }) => {
  let online = true;
  const asked = await phone(page, {
    home: { device: 'Laptop', cloud: null, keeps: true },
    search: (body: Record<string, unknown>) => online ? { source: 'home', device: 'Laptop', text: `[1] ${body.mode}: Heron` }
      : { source: 'local', reason: 'No paired laptop is reachable. Open Istaryo on your laptop and keep it online.',
        results: [{ kind: 'Note', id: 'n1', title: 'Trip', excerpt: 'Heron tickets' }] },
  });
  await page.getByRole('button', { name: 'Add' }).click();
  await page.getByRole('menuitem', { name: 'Search your memory' }).click();
  // The desktop Search page's body (T-hn0qf): satellite-search.spec.ts covers its memory nodes and preview.
  const form = page.getByRole('form', { name: 'Search memories' });
  await form.getByLabel('Search query', { exact: true }).fill('heron');
  await form.getByRole('button', { name: 'Search', exact: true }).click();
  await expect(page.getByText('[1] search: Heron')).toBeVisible();
  expect(asked.filter(([op]) => op === 'search')).toEqual([['search',
    { query: 'heron', mode: 'search', nodes: true, filters: { project: '', type: '', method: 'hybrid' } }]]);
  online = false;
  await form.getByRole('button', { name: 'Search', exact: true }).click();
  await expect(page.locator('p[role=alert]')).toContainText('No paired laptop is reachable');
  await expect(page.getByText('Heron tickets')).toBeVisible();
});

test('shares list their state and a share can be sent from the page or again', async ({ page }) => {
  const first = { id: 's1', at: 1797700000, state: 'unconfirmed', error: 'Laptop did not answer in time', device: 'Laptop',
    kind: 'URL', preview: 'https://example.org/a' };
  let shared = [first];
  const asked = await phone(page, { home: { device: 'Laptop', cloud: null, keeps: true }, shares: () => shared, share: () => shared,
    'share-retry': () => (shared = [{ ...first, state: 'waiting', error: '' }]) });
  await page.getByRole('button', { name: 'Add' }).click();
  await page.getByRole('menuitem', { name: 'Shared' }).click();
  await expect(page.getByText('Laptop did not confirm it: Laptop did not answer in time. It may be stored already.')).toBeVisible();
  // The desktop's Add to memory card (T-hn0qf): Text, through the share outbox.
  await page.getByRole('button', { name: /^Text/ }).click();
  await page.getByLabel('Text', { exact: true }).fill('Remember the blue door');
  await page.getByRole('button', { name: 'Send to memory' }).click();
  await page.getByRole('button', { name: 'Send again' }).click();
  await expect(page.getByText('Waiting for your laptop')).toBeVisible();
  expect(asked.find(([op]) => op.startsWith('share'))).toEqual(['shares', {}]);
  expect(asked.filter(([op]) => op === 'share' || op === 'share-retry')).toEqual([
    ['share', { text: 'Remember the blue door' }], ['share-retry', { id: 's1' }]]);
});

// scroll="page" (T-hh9tz review): the page around the chat scrolls, each
// question follows to its answer, and Jump to latest brings back a reader who
// scrolled up.
test('the chat follows each question to its answer, and Jump to latest returns a reader who scrolled up', async ({ page }) => {
  const long = 'A long answer line that fills the phone screen. '.repeat(24);
  await phone(page, { home: { device: 'Laptop', cloud: null, keeps: true } },
    [1, 2, 3].map(i => [event({ type: 'source', device: 'Laptop' }), event({ type: 'chat', where: 'home', id: 'c-new', device: 'fp',
      device_name: 'Laptop', title: 'Question 1' }), event({ type: 'token', text: `Answer ${i}. ${long}` })]));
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

for (const [width, height] of [[412, 915], [900, 1500], [1500, 900]]) {
  test(`a short chat keeps its message box at the bottom of the screen, as ChatGPT does, at ${width}×${height}`, async ({ page }) => {
    // Ask opens from the phone's bar; the sidebar from 1024 px has New chat instead.
    await phone(page, { home: { device: 'Laptop', cloud: null, keeps: true } },
      [[event({ type: 'source', device: 'Laptop' }), event(kept), event({ type: 'token', text: 'On Friday.' })]]);
    await page.setViewportSize({ width, height });
    const note = page.getByText(/^Answers come from Laptop/);
    // Between the box and the page's bottom edge (the phone's bottom bar, while it shows, is below that):
    // only the line naming the laptop and the page's padding.
    const gap = () => note.evaluate(el =>
      document.getElementById('satellite-page')!.getBoundingClientRect().bottom - el.getBoundingClientRect().bottom);
    await expect.poll(gap, { message: `empty Ask at ${width}×${height}` }).toBeLessThan(48);
    await expectPageFrame(page, 'Ask', 768);
    await page.getByLabel('Message', { exact: true }).fill('When is the launch?');
    await page.getByRole('button', { name: 'Send' }).click();
    await expect(page.getByText('On Friday.')).toBeVisible();
    await expect.poll(gap, { message: `one turn at ${width}×${height}` }).toBeLessThan(48);
  });
}

test('a phone lists chats by day, opens one, and Back returns to the list', async ({ page }) => {
  await page.setViewportSize({ width: 412, height: 915 });
  const today = Math.floor(Date.now() / 1000);
  const yesterday = Math.floor(new Date(new Date().setHours(12, 0, 0, 0) - 86400000).getTime() / 1000);
  const asked = await phone(page, {
    home: { device: 'Laptop', cloud: null, keeps: true },
    chats: { device: 'Laptop', home: [
      { id: 'c-today', title: 'Launch day', updated_at: today, kind: 'chat', device: 'fp' },
      { id: 'c-yday', title: 'Yesterday notes', updated_at: yesterday, kind: 'chat', device: 'fp' },
    ], phone: [{ id: 'p1', title: 'On the train', updated_at: today }] },
    'chat-open': { where: 'home', id: 'c-today', title: 'Launch day', messages: [
      { role: 'user', content: 'When?' }, { role: 'assistant', content: 'Friday.', source: 'From Laptop' }] },
  }, [[event({ type: 'source', device: 'Laptop' }), event({ type: 'token', text: 'Pack light.' })]]);
  const bar = page.getByRole('navigation', { name: 'Satellite' });
  await expect(page.getByRole('heading', { name: 'Today' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Yesterday' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'On this phone' })).toBeVisible();
  await expect(page.getByText('Launch day')).toBeVisible();
  await expect(page.getByText('On the train')).toBeVisible();
  await expect(bar).toBeVisible();
  await page.getByRole('button', { name: 'Launch day' }).click();
  await expect.poll(() => asked.filter(([op]) => op === 'chat-open')).toEqual([
    ['chat-open', { where: 'home', id: 'c-today', device: 'fp' }]]);
  await expect(page.getByRole('heading', { name: 'Launch day', level: 1 })).toBeVisible();
  await expect(page.getByText('Friday.')).toBeVisible();
  await expect(bar).toBeHidden();
  await page.getByLabel('Message', { exact: true }).fill('What should I pack?');
  await page.getByRole('button', { name: 'Send' }).click();
  await expect(page.getByText('Pack light.')).toBeVisible();
  expect(asked.filter(([op]) => op === 'chat')).toEqual([
    ['chat', { message: 'What should I pack?', chat: { where: 'home', id: 'c-today', device: 'fp' } }]]);
  await page.getByRole('button', { name: 'Back' }).click();
  await expect(page.getByRole('heading', { name: 'Ask', level: 1 })).toBeVisible();
  await expect(bar).toBeVisible();
});

test('Stop keeps the turn stopped, and Retry asks the same question again, kept once in its chat', async ({ page }) => {
  let release: () => void = () => {};
  const held = new Promise<void>(resolve => { release = resolve; });
  const bodies: Record<string, unknown>[] = [];
  await page.route('**/api/**', async route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    const body = req.postDataJSON() ?? {};
    if (path === '/api/satellite/chat') {
      bodies.push(body);
      if (bodies.length === 1) await held;
      const lines = bodies.length === 1
        ? [event({ type: 'source', device: 'Laptop' }), event({ type: 'token', text: 'Too late.' })]
        : bodies.length === 2
          ? [event({ type: 'source', device: 'Laptop' }), event({ type: 'chat', where: 'home', id: 'c-new', device: 'fp',
            device_name: 'Laptop', title: 'Hello' }), event({ type: 'error', error: 'Laptop could not answer: busy' })]
          : [event({ type: 'source', device: 'Laptop' }), event({ type: 'token', text: 'All good.' })];
      return route.fulfill({ contentType: 'application/x-ndjson', body: lines.map(l => l + '\n').join('') });
    }
    const op = path.split('/').pop()!;
    if (path.includes('/ask/')) {
      const reply = ({ home: { device: 'Laptop', cloud: null, keeps: true }, chats: { home: [], phone: [] } } as Record<string, unknown>)[op];
      return route.fulfill({ json: reply ?? {} });
    }
    await route.fulfill({ json: path.endsWith('/status') ? { pairs: [{ name: 'Laptop', workspace: 'team' }], pairing: {} } : {} });
  });
  await page.goto('/satellite/#dashboard=unlock');
  await page.getByRole('button', { name: 'Ask', exact: true }).click();
  await page.getByLabel('Message', { exact: true }).fill('Hello');
  await page.getByRole('button', { name: 'Send' }).click();
  await expect(page.getByRole('button', { name: 'Stop' })).toBeVisible();
  await page.getByRole('button', { name: 'Stop' }).click();
  release();
  await expect(page.getByText('Stopped')).toBeVisible();
  await page.getByLabel('Message', { exact: true }).fill('Hello');
  await page.getByRole('button', { name: 'Send' }).click();
  await expect(page.getByRole('alert').filter({ hasText: 'The reply failed' })).toContainText('Laptop could not answer: busy');
  await page.getByRole('button', { name: 'Retry' }).click();
  await expect(page.getByText('All good.')).toBeVisible();
  // The laptop keeps the question from the failed turn, so the retry says not to keep it again.
  expect(bodies.slice(1)).toEqual([{ message: 'Hello' },
    { message: 'Hello', chat: { where: 'home', id: 'c-new', device: 'fp' }, retry: true }]);
});

test('on a tablet the sidebar lists chats, opening one and New chat start over', async ({ page }) => {
  await page.setViewportSize({ width: 1500, height: 900 });
  const today = Math.floor(Date.now() / 1000);
  const asked: [string, Record<string, unknown>][] = [];
  let opened: () => void = () => {};
  const opening = new Promise<void>(resolve => { opened = resolve; });
  await page.route('**/api/**', async route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    const body = req.postDataJSON() ?? {};
    if (path === '/api/satellite/chat') {
      asked.push(['chat', body]);
      return route.fulfill({ contentType: 'application/x-ndjson', body: [
        event({ type: 'source', device: 'Laptop' }),
        event({ type: 'chat', where: 'home', id: 'c-new', device: 'fp', device_name: 'Laptop', title: 'A new question' }),
        event({ type: 'token', text: 'Here.' }),
      ].map(l => l + '\n').join('') });
    }
    const op = path.split('/').pop()!;
    if (path.includes('/ask/')) {
      asked.push([op, body]);
      if (op === 'chat-open') await opening;
      const replies: Record<string, unknown> = {
        home: { device: 'Laptop', cloud: null, keeps: true },
        chats: { device: 'Laptop', home: [{ id: 'c-today', title: 'Launch day', updated_at: today, device: 'fp' }], phone: [] },
        'chat-open': { where: 'home', id: 'c-today', title: 'Launch day', messages: [
          { role: 'user', content: 'When?' }, { role: 'assistant', content: 'Friday.', source: 'From Laptop' }] },
      };
      return route.fulfill({ json: replies[op] ?? {} });
    }
    await route.fulfill({ json: path.endsWith('/status') ? { pairs: [{ name: 'Laptop', workspace: 'team' }], pairing: {} } : {} });
  });
  await page.goto('/satellite/#dashboard=unlock');
  const chats = page.getByRole('complementary').getByRole('region', { name: 'Chats' });
  await expect(chats.getByRole('heading', { name: 'Today' })).toBeVisible();
  await chats.getByRole('button', { name: 'Launch day' }).click();
  await expect(page.getByRole('heading', { name: 'Launch day', level: 1 })).toBeVisible();
  // Until the chat's turns arrive, a question can be typed but not sent: they would replace it.
  await page.getByLabel('Message', { exact: true }).fill('Typed while it opens');
  await expect(page.getByRole('button', { name: 'Send' })).toBeDisabled();
  opened();
  await expect(page.getByText('Friday.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Send' })).toBeEnabled();
  await page.getByLabel('Message', { exact: true }).fill('');
  await expect(chats.getByRole('button', { name: 'Launch day' })).toHaveAttribute('aria-current', 'page');
  await page.getByRole('complementary').getByRole('button', { name: 'New chat' }).click();
  await expect(page.getByText('Friday.')).toHaveCount(0);
  await page.getByLabel('Message', { exact: true }).fill('A new question');
  await page.getByRole('button', { name: 'Send' }).click();
  await expect(page.getByText('Here.')).toBeVisible();
  expect(asked.filter(([op]) => op === 'chat')).toEqual([['chat', { message: 'A new question' }]]);
});

// A laptop's reply carries its tool calls without their results (T-btq8e, ADR 0548).
const calls = [
  ['search', 'launch venue', false], ['get_memory', 'm-41', false], ['file_chunks', 'docs/launch/plan.md', false],
  ['search', 'Heron hall booking', false], ['read_source', 'notes/venues/heron-hall.md', true], ['kg_query', 'Launch', false],
  ['neighbors', 'm-41', false],
] as const;
const live = calls.flatMap(([name, summary, failed]) => [event({ type: 'tool', name, summary }), event({ type: 'tool_done', name, failed })]);
const stored = calls.map(([name, summary, failed]) => ({ role: 'tool', name, summary, failed }));

test('a reply shows its tool calls as rows, three or more folded into one, live and in an opened chat', async ({ page }) => {
  await page.setViewportSize({ width: 412, height: 915 });
  const today = Math.floor(Date.now() / 1000);
  await phone(page, {
    home: { device: 'Laptop', cloud: null, keeps: true },
    chats: { device: 'Laptop', home: [{ id: 'c-venue', title: 'Where is the launch?', updated_at: today, kind: 'chat', device: 'fp' }], phone: [] },
    'chat-open': { where: 'home', id: 'c-venue', title: 'Where is the launch?', messages: [
      { role: 'user', content: 'Where is the launch?' }, ...stored,
      { role: 'assistant', content: 'At **Heron hall**, on Friday.', source: 'From Laptop' }] },
  }, [[event({ type: 'source', device: 'Laptop' }), event(kept), ...live.slice(0, 4),
    event({ type: 'token', text: 'Let me check the venue. ' }), ...live.slice(4),
    event({ type: 'token', text: 'The launch is at **Heron hall**.' })]]);
  await page.getByLabel('Message', { exact: true }).fill('When is the launch?');
  await page.getByRole('button', { name: 'Send' }).click();
  const answer = page.getByRole('article', { name: "Istaryo's reply" });
  await expect(answer.getByText('The launch is at Heron hall.')).toBeVisible();
  // Two calls before the first words stay rows of their own, with what each looked at; they do not open.
  await expect(answer.getByText('Searched memory', { exact: true })).toBeVisible();
  await expect(answer.getByText('launch venue', { exact: true })).toBeVisible();
  await expect(answer.getByText('m-41', { exact: true }).first()).toBeVisible();
  await expect(answer.getByRole('button', { name: /Searched memory/ })).toHaveCount(0);
  // The five after them fold into one row; the failed call stays in view under it.
  const run = answer.getByRole('button', { name: '5 tool calls: Read 2, Search 2, Facts 1; 1 failed' });
  await expect(run).toBeVisible();
  await expect(answer.getByLabel('Failed', { exact: true })).toHaveCount(1);
  await expect(answer.getByText('notes/venues/heron-hall.md')).toBeVisible();
  await expect(answer.getByText('Heron hall booking')).toHaveCount(0);
  await run.click();
  await expect(answer.getByText('Heron hall booking')).toBeVisible();
  await expect(answer.getByText('Queried the knowledge graph')).toBeVisible();
  await expect(answer.getByText('Found related memories')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(412);

  // The stored chat opens with its calls in their place, folded the same way.
  await page.getByRole('button', { name: 'Back' }).click();
  await page.getByRole('button', { name: 'Where is the launch?' }).click();
  const opened = page.getByRole('article', { name: "Istaryo's reply" });
  await expect(opened.getByText('At Heron hall, on Friday.')).toBeVisible();
  await expect(opened.getByRole('button', { name: '7 tool calls: Search 3, Read 3, Facts 1; 1 failed' })).toBeVisible();
  await expect(opened.getByText('From Laptop', { exact: true })).toBeVisible();
});

test("Ask's turns: calls end by name, a reply's words gather, and an opened chat's calls join the reply after them", () => {
  let steps = withText(withText([], 'Let me '), 'look.');
  steps = [...steps, toolStep({ name: 'search', summary: 'launch' }, 'running'), toolStep({ name: 'search', summary: 'venue' }, 'running')];
  steps = ended(steps, 'search', true);
  expect(steps.map(step => step.kind === 'tool' ? step.remote : step)).toEqual([
    { kind: 'text', text: 'Let me look.' }, { summary: 'launch', state: 'running' }, { summary: 'venue', state: 'error' }]);
  expect(ended(steps, 'kg_query', false)).toBe(steps);
  // An older laptop never says a call ended: once the reply is over, it no longer runs.
  expect(settled(steps).map(step => step.kind === 'tool' && step.remote?.state)).toEqual([false, undefined, 'error']);
  const turns = openedTurns([
    { role: 'user', content: 'When?' }, { role: 'tool', name: 'search', summary: 'launch', failed: false },
    { role: 'assistant', content: 'Friday.', source: 'From Laptop' }, { role: 'assistant', content: 'Also Monday.' },
    { role: 'system', content: 'never shown' }, { role: 'user', content: 'Thanks' },
  ]);
  expect(turns.map(turn => [turn.role, turn.role === 'user' ? turn.content : turn.steps.map(step => step.kind)])).toEqual([
    ['user', 'When?'], ['assistant', ['tool', 'text']], ['assistant', ['text']], ['user', 'Thanks']]);
  expect(turns[1].source).toBe('From Laptop');
  expect(reply()).toEqual({ role: 'assistant', content: '', steps: [], notes: [] });
});

const model = { able: true, title: 'Qwen3.5 2B', bytes: 1329934944, installed: false, downloading: null, kept: 0, first: true, window: 65536, error: null };

for (const width of [360, 900]) {
  test(`the model on this device downloads, answers without a laptop and is removed, at ${width} px (ADR 0646)`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    let state: Record<string, unknown> = { ...model };
    const sent: string[] = [];
    page.on('dialog', async dialog => {
      if (dialog.message() !== 'model') return dialog.accept('');
      const action = dialog.defaultValue();
      if (action) sent.push(action);
      if (action === 'download') state = { ...state, downloading: 0 };
      else if (action === 'cancel') state = { ...state, downloading: null, kept: 664967472 };
      else if (action === 'remove') state = { ...model };
      else if (action === 'first' || action === 'last') state = { ...state, first: action === 'first' };
      else if (state.downloading === 0) state = { ...state, downloading: 664967472 };
      await dialog.accept(JSON.stringify(state));
    });
    await phone(page, { home: () => ({ device: null, cloud: { kind: 'openai', title: 'OpenAI', model: 'gpt-x', host: 'api.openai.com', key: true }, model: state, keeps: false }) },
      [[event({ type: 'chat', where: 'phone', id: 'p1', title: 'Hello' }), event({ type: 'source', here: 'Qwen3.5 2B' }),
        event({ type: 'status', text: 'Reading… 50 %' }), event({ type: 'token', text: 'By my beard.' })]]);
    await expect(page.getByText('OpenAI answers without your memory', { exact: false })).toBeVisible();
    await page.getByText('Chat without a laptop', { exact: true }).click();
    const card = page.getByRole('region', { name: 'Model on this device' });
    await card.getByRole('button', { name: 'Download, 1.3 GB' }).click();
    await expect(card.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '50');
    await expect(card.getByText('50 % of 1.3 GB')).toBeVisible();
    await card.getByRole('button', { name: 'Pause' }).click();
    await card.getByRole('button', { name: 'Go on, 50 % of 1.3 GB done' }).click();
    await expect(card.getByRole('progressbar')).toBeVisible();
    state = { ...state, downloading: null, kept: 0, installed: true };  // the host has finished and checked the file
    await expect(card.getByText('It can hold about 49,000 words at once with the memory free now.')).toBeVisible();
    await expect(page.getByText('Qwen3.5 2B on this device answers without your memory', { exact: false })).toBeVisible();
    await card.getByLabel('Who answers without a laptop').selectOption('OpenAI');
    await expect(page.getByText('OpenAI answers without your memory', { exact: false })).toBeVisible();
    await card.getByLabel('Who answers without a laptop').selectOption('This device');
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);

    await card.getByRole('button', { name: 'Remove', exact: true }).click();
    await card.getByRole('button', { name: 'Keep' }).click();
    await card.getByRole('button', { name: 'Remove', exact: true }).click();
    await card.getByRole('button', { name: 'Remove model' }).click();
    await expect(card.getByRole('button', { name: 'Download, 1.3 GB' })).toBeVisible();
    expect(sent).toEqual(['download', 'cancel', 'download', 'last', 'first', 'remove']);

    await page.getByLabel('Message', { exact: true }).fill('Hello');
    await page.getByRole('button', { name: 'Send' }).click();
    await expect(page.getByText('By my beard.')).toBeVisible();
    await expect(page.getByText('From Qwen3.5 2B on this device, without your memory')).toBeVisible();
  });
}

test('a chat that the first answer starts keeps the conversation, and opening another chat ends it', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const echo = spoken(page);
  await phone(page, {
    home: { device: 'Laptop', cloud: null, keeps: true },
    chats: { device: 'Laptop', home: [{ id: 'c-old', title: 'The mine', updated_at: Date.now() / 1000 }], phone: [], note: '' },
    'chat-open': { where: 'home', id: 'c-old', device: 'fp', title: 'The mine', messages: [{ role: 'user', content: 'How deep?' }, { role: 'assistant', content: 'Deep.' }] },
  }, [[event({ type: 'source', device: 'Laptop' }), event(kept), event({ type: 'token', text: 'On Friday.' })]], '&open=page:talk');
  await expect(echo.panel).toBeVisible();
  const question = await echo.ask('When is the launch?');
  await expect.poll(() => echo.answer(question)).toBe('On Friday.');
  await echo.tell({ state: 'listening' });
  await expect(echo.panel).toBeVisible();
  await page.getByRole('button', { name: 'The mine' }).click();
  await expect(page.getByText('Deep.', { exact: true })).toBeVisible();
  await expect(echo.panel).toHaveCount(0);
  await expect.poll(() => echo.asked).toEqual(['talk start', 'talk end']);
});

test('what Echo looks up or adds on the device is read aloud and never reaches Chat', async ({ page }) => {
  const echo = spoken(page);
  const asked = await phone(page, { home: { device: 'Laptop', cloud: null, keeps: true }, echo: { said: 'Nothing waits for you.' } });
  await page.getByRole('button', { name: 'Talk', exact: true }).click();
  const question = await echo.ask('what needs me');
  await expect(page.getByText('Nothing waits for you.')).toBeVisible();
  await expect(page.getByText('Done on this device, not kept in the chat')).toBeVisible();
  await expect.poll(() => echo.said).toEqual([{ number: question, text: 'Nothing waits for you.', last: true }]);
  expect(asked.filter(([op]) => op === 'echo' || op === 'chat')).toEqual([['echo', { text: 'what needs me' }]]);
});

test('a long chat says what its answer read, and a chat this phone keeps can be deleted', async ({ page }) => {
  const older = 'This chat is long: it read the newer messages, its own notes on the older messages and the 3 older parts that fit your question best';
  const deleted: unknown[] = [];
  let listed = [{ id: 'p1', title: 'The mine', updated_at: Date.now() / 1000 }];
  await phone(page, {
    home: { device: null, cloud: null, model: { ...model, installed: true }, keeps: false },
    chats: () => ({ device: null, home: [], phone: listed, note: '' }),
    'chat-open': { where: 'phone', id: 'p1', title: 'The mine', messages: [{ role: 'user', content: 'How deep?' }, { role: 'assistant', content: 'Deep.' }] },
    'chat-delete': (body: unknown) => { deleted.push(body); listed = []; return { device: null, home: [], phone: [], note: '' }; },
  }, [[event({ type: 'source', here: 'Qwen3.5 2B' }), event({ type: 'source', here: 'Qwen3.5 2B', older }), event({ type: 'token', text: 'Nine doors.' })]]);
  await expect(page.getByRole('button', { name: 'Delete chat' })).toHaveCount(0);
  await page.getByRole('button', { name: 'The mine' }).click();
  await page.getByLabel('Message', { exact: true }).fill('How many doors?');
  await page.getByRole('button', { name: 'Send' }).click();
  await expect(page.getByText(`From Qwen3.5 2B on this device, without your memory. ${older}.`)).toBeVisible();
  await page.getByRole('button', { name: 'Delete chat' }).click();
  await page.getByRole('button', { name: 'Keep' }).click();
  expect(deleted).toEqual([]);
  await page.getByRole('button', { name: 'Delete chat' }).click();
  await page.getByRole('button', { name: 'Delete', exact: true }).click();
  await expect(page.getByText('Nine doors.')).toHaveCount(0);
  expect(deleted).toEqual([{ id: 'p1' }]);
});

test('a device that cannot run the model shows no card for it', async ({ page }) => {
  await phone(page, { home: { device: null, cloud: null, model: null, keeps: false } });
  await page.getByText('Chat without a laptop', { exact: true }).click();
  await expect(page.getByLabel('Provider')).toBeVisible();
  await expect(page.getByRole('region', { name: 'Model on this device' })).toHaveCount(0);
});

test('the card says when too little memory is free and why a download failed', async ({ page }) => {
  const error = 'Not enough space: the model needs 1.3 GB, and some to spare.';
  await phone(page, { home: { device: null, cloud: null, model: { ...model, installed: true, window: 0, error }, keeps: false } });
  await page.getByText('Chat without a laptop', { exact: true }).click();
  await expect(page.getByText('Too little memory is free for it now. Close other apps to use it.')).toBeVisible();
  await expect(page.getByRole('alert').filter({ hasText: error })).toBeVisible();
});
