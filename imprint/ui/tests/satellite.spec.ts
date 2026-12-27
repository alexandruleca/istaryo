import { expect, test, type Page } from '@playwright/test';
import { NotesApi } from './notes-fixtures';
import { answerNative, phoneBoard, phoneTask } from './satellite-fixtures';

test.use({ viewport: { width: 360, height: 740 } });

const PREVIEW = '<p>Local preview</p><script>parent.document.title="ran"</script>';

async function phone(page: Page, grant = true, opened = '', extra: Record<string, unknown> = {}) {
  const calls: string[] = [];
  const writes: unknown[] = [];
  const notes = new NotesApi([]);
  const prompt = { id: 'perm', kind: 'permission', tool: 'Bash', preview: 'printf hello', questions: [], suggestions: [] };
  const agent = { id: 'a', workspace: 'team', state: 'needs_answer', name: 'Field agent', prompts: [prompt], dispatched: { run: 'r' } };
  const data: Record<string, unknown> = {
    status: { pairs: [{ name: 'Laptop', workspace: 'team' }], pairing: {}, push: 'ntfy.example.org', channel: 'stable' },
    board: phoneBoard([{ id: 'T-test', project: 'field', status: 'backlog', title: 'Plans', priority: 'P2' }],
      [{ id: 'T-feat', project: 'field', status: 'in_progress', title: 'Field launch', priority: 'P1' }]),
    task: phoneTask({ id: 'T-test', project: 'field', status: 'review', priority: 'P2', title: 'Plans', description: 'Check the plans',
      acceptance: [], comments: [] }),
    needs: [],
    live: [{ name: 'Laptop', fingerprint: 'fp', online: true, answer_workspaces: grant ? ['team'] : [], report: { agents: [agent] } }],
    // read/artifacts answers the desktop's ArtifactCard (T-q28an).
    artifacts: [{ id: 'paper', title: 'Brief', kind: 'page', description: '', project: null, tags: [], pinned: false, created_at: 1797700000,
      updated_at: 1797700000, number: 1, latest: 'v', by: { kind: 'user' }, created_by: { kind: 'user' }, thumbnail: false, link: '' }],
    artifact: { id: 'paper', title: 'Brief', kind: 'page', tags: [], latest: 'v', number: 1, version: 'v', type: 'text/html',
      path: 'index.html', files: ['index.html'], text: PREVIEW, comments: [],
      versions: [{ id: 'v', number: 1, kind: 'page', entry: 'index.html', note: '', at: 0, by: { kind: 'agent', name: 'Ada' },
        files: [{ path: 'index.html', size: PREVIEW.length, type: 'text/html' }], size: PREVIEW.length, pruned: false, kept: false,
        view: '/artifact/k/paper/v/index.html' }],
      discussion: { artifact: 'paper', version: 'v', number: 1, open: 0, comments: [] } },
    conversation: { client: 'claude', entries: [], start: 0, next: 0, size: 0, more_before: false, messages: [], transcript: true },
    history: [],
    ...extra,
  };
  await page.route('**/api/**', async route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    calls.push(path);
    expect(req.headers()['x-imprint-dashboard']).toBe('unlock');
    if (path === '/api/satellite/note/create') writes.push(['note/create', req.postDataJSON()]);
    if (path.startsWith('/api/satellite/note/')) return notes.answerSatellite(route);
    if (path.includes('/change/')) writes.push([path.split('/').pop(), req.postDataJSON()]);
    // A view may answer by what it is asked, as read/schedule does by its view.
    const view = data[path.split('/').pop()!];
    await route.fulfill({ json: (typeof view === 'function' ? view(req.postDataJSON() ?? {}) : view) ?? {} });
  });
  // A Version's files, as the phone's server shows them to the viewer's frame (satellite_files.py).
  await page.route('**/artifact/k/paper/v/index.html', route => route.fulfill({ body: PREVIEW, headers: {
    'Content-Type': 'text/html; charset=utf-8', 'Content-Security-Policy': "default-src 'none'; script-src 'unsafe-inline'; sandbox allow-scripts" } }));
  await page.goto('/satellite/#dashboard=unlock' + opened);
  // A notification opens an agent's session at its prompt, or a Task on the Board (ADR 0539).
  if (opened.startsWith('&open=page:')) return { calls, writes };
  const heading = opened.startsWith('&open=agent:') ? 'Field agent' : opened.startsWith('&open=task:') ? 'Board' : 'Ranyar';
  await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible();
  expect(page.url()).not.toContain('unlock');
  return { calls, writes };
}

/** Open the agent's session from Agents, in the phone's bottom bar. */
async function session(page: Page) {
  await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'Agents', exact: true }).click();
  await page.getByRole('button', { name: /Field agent/ }).click();
  await expect(page.getByRole('heading', { name: 'Field agent', level: 1 })).toBeVisible();
}

/** The phone's bottom bar has Home, Ask, Agents, Notes and More; More lists the rest. */
async function more(page: Page, name: string) {
  await page.getByRole('button', { name: 'More', exact: true }).click();
  await page.getByRole('navigation', { name: 'More pages' }).getByRole('button', { name: new RegExp('^' + name) }).click();
}

test('the phone shows portable pages and writes Tasks and Notes to the local backend', async ({ page }) => {
  const { calls, writes } = await phone(page);
  await expect(page.getByRole('navigation')).toHaveCount(1);
  await expect(page.getByRole('link')).toHaveCount(0);
  await more(page, 'Board');
  // Its Tasks by column, and its Features under the status their Tasks add up to.
  await expect(page.getByRole('button', { name: 'P2 · T-test · field Plans' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'P1 · T-feat · field Field launch' })).toBeVisible();
  await page.getByText('New Task').click();
  await page.getByLabel('Task title').fill('Plans');
  await page.getByLabel('Project').fill('field');
  await page.getByText('Add to Backlog').click();
  await expect(page.getByText('New Task')).toBeVisible();
  await page.getByRole('button', { name: 'Notes' }).click();
  await page.getByRole('button', { name: 'New note', exact: true }).click();
  await page.getByRole('textbox', { name: 'Note', exact: true }).fill('Local draft');
  await expect(page.getByTestId('note-saved')).toContainText('Saved');
  await page.getByRole('button', { name: 'Back to the list' }).click();
  await expect(page.getByRole('button', { name: /Local draft/ })).toBeVisible();
  expect(writes).toEqual([['create', { title: 'Plans', project: 'field', description: '' }],
    ['note/create', { id: expect.stringMatching(/^[0-9a-f]{32}$/), title: '', body: 'Local draft' }]]);
  await page.getByRole('button', { name: 'More', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Skills and personas' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Core memories' })).toBeVisible();
  await page.getByRole('button', { name: 'Artifacts' }).click();
  await page.getByText('Brief').click();
  await expect(page.frameLocator('iframe').getByText('Local preview')).toBeVisible();
  await expect(page.locator('iframe')).toHaveAttribute('sandbox', 'allow-scripts');
  expect(await page.title()).not.toBe('ran');
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360);
  expect(calls.every(path => path.startsWith('/api/satellite/'))).toBe(true);
});

test('a canceled answer requires another native confirmation, as do messages and stops', async ({ page }) => {
  const { writes } = await phone(page);
  const approvals: unknown[] = [];
  page.on('dialog', async dialog => {
    expect(dialog.message()).toBe('agent');
    approvals.push(JSON.parse(dialog.defaultValue()));
    await answerNative(dialog, approvals.length === 1 ? null : { state: 'delivered' });
  });
  await session(page);
  const allow = page.getByRole('button', { name: 'Allow', exact: true });
  await allow.click();
  await expect(page.getByText('Confirmation canceled.')).toBeVisible();
  await allow.click();
  await expect(page.getByTestId('prompt-answered')).toBeVisible();
  await page.getByLabel('Message to Field agent').fill('Go ahead');
  await page.getByRole('button', { name: 'Send', exact: true }).click();
  await expect(page.getByLabel('Message to Field agent')).toHaveValue('');
  await page.getByRole('button', { name: 'Stop run' }).click();
  // It says first what ends, and asks nothing of the app until that is confirmed.
  const ends = page.getByRole('alertdialog', { name: 'Stop Field agent?' });
  await expect(ends).toBeVisible();
  expect(approvals).toHaveLength(3);
  await ends.getByRole('button', { name: 'Stop run' }).click();
  await expect.poll(() => approvals.length).toBe(4);
  const answer = { fingerprint: 'fp', op: 'answer', body: { agent: 'a', prompt: 'perm', answer: { decision: 'allow' } } };
  expect(approvals).toEqual([answer, answer, { fingerprint: 'fp', op: 'message', body: { agent: 'a', text: 'Go ahead', waits: { title: 'Field agent' } } },
    { fingerprint: 'fp', op: 'stop', body: { agent: 'a', run: 'r' } }]);
  expect(writes).toEqual([]);
});

test('the laptop can withhold the grant while continuing to show its agents', async ({ page }) => {
  await phone(page, false);
  await session(page);
  await expect(page.getByRole('button', { name: 'Allow', exact: true })).toBeDisabled();
  await expect(page.getByLabel('Message to Field agent')).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Stop run' })).toHaveCount(0);
});

test('a notification opens the prompt it names in its session, or its Task, after unlock and while open', async ({ page }) => {
  await phone(page, true, '&open=agent:perm');
  await expect(page.locator('[data-focused]')).toContainText('printf hello');
  expect(page.url()).not.toContain('open=');
  // The Android host sets the fragment again when another notification is tapped.
  await page.evaluate(() => { window.location.hash = 'open=task:T-test'; });
  await expect(page.getByRole('heading', { name: 'Plans' })).toBeVisible();
  await expect(page.getByText('Check the plans')).toBeVisible();
  await more(page, 'Needs you');
  await expect(page.locator('[data-focused]')).toHaveCount(0);
  await more(page, 'Board');
  await expect(page.getByText('New Task')).toBeVisible();
});

test('Devices names the push service and offers updates only through the Android host', async ({ page }) => {
  const { writes } = await phone(page);
  const asked: string[] = [];
  page.on('dialog', async dialog => {
    // The PIN's card on the same page asks the host too (ADR 0622).
    if (dialog.message() === 'pin') return dialog.accept(JSON.stringify({ minutes: 30 }));
    // So do the cards of the floating button, the lights, "Listen Echo", Echo over other apps, Echo's voice and the model, which are not under test here.
    if (['floating-button', 'lights', 'listen-echo', 'echo-place', 'voices', 'model'].includes(dialog.message())) return dialog.dismiss();
    expect(dialog.message()).toBe('update');
    asked.push(dialog.defaultValue());
    const ready = asked.includes('check') ? '0.82.0' : null;
    await dialog.accept(JSON.stringify({ version: '0.81.0', status: ready ? 'Istaryo Ranyar 0.82.0 is ready to install' : 'Up to date', checked: 0, ready }));
  });
  await more(page, 'Devices');
  await expect(page.getByText('Through ntfy.example.org, end-to-end encrypted.')).toBeVisible();
  await expect(page.getByText('istaryo config set sync.push_hosts push.quentistaryo.com,ntfy.example.org')).toBeVisible();
  await expect(page.getByText('Istaryo Ranyar 0.81.0')).toBeVisible();
  await page.getByLabel('Update channel').selectOption('dev');
  await page.getByText('Check for updates').click();
  await page.getByText('Install 0.82.0').click();
  // A ready update can still be checked again.
  await expect(page.getByText('Check for updates')).toBeVisible();
  expect(asked.slice(0, 1)).toEqual(['status']);
  expect(asked).toContain('check');
  expect(asked).toContain('install');
  expect(writes).toEqual([['update-channel', { channel: 'dev' }]]);
});

/** The floating button over other apps opens Ranyar with one of its actions in the address, as a notification does. */
const OPENS: [string, RegExp][] = [['record', /^Recordings$/], ['agents', /^Agents$/], ['needs', /^Needs you$/]];
for (const [action, heading] of OPENS) {
  test(`the floating button's ${action} opens its page after the PIN and once Ranyar is open`, async ({ page }) => {
    await phone(page, true, '&open=page:' + action, { recordings: { recordings: [], devices: [] } });
    await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible();
    expect(page.url()).not.toContain('open=');
    await page.getByRole('button', { name: 'Notes' }).first().click();
    await expect(page.getByRole('heading', { name: heading, level: 1 })).toHaveCount(0);
    await page.evaluate(name => { window.location.hash = 'open=page:' + name; }, action);
    await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible();
  });
}

test('an unknown page in the address opens Home', async ({ page }) => {
  await phone(page, true, '&open=page:cellar');
  await expect(page.getByRole('heading', { name: 'Ranyar', level: 1 })).toBeVisible();
});

test('without the Android host the Devices page leaves updates out', async ({ page }) => {
  await phone(page);
  page.on('dialog', dialog => dialog.dismiss());
  await more(page, 'Devices');
  await expect(page.getByRole('heading', { name: 'Notifications' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Updates' })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Floating button' })).toHaveCount(0);
});

const meeting = { id: 'r1', title: 'Standup', project: 'meetings', status: 'ready', started_at: 1900000000, duration: 754, error: '',
  audio_bytes: 2900000, transcript: true, speakers: ['Speaker 2', 'You'], transcriber: 'Laptop', takes_recordings: true,
  audio: '/recording-audio/' + '0'.repeat(64) + '/r1' };

test('a meeting is recorded natively and its transcript shows who spoke', async ({ page }) => {
  const waiting = { ...meeting, id: 'r2', title: 'Retro', status: 'stopped', transcript: false, speakers: [],
    transcriber: 'Old laptop', takes_recordings: false };
  const { writes } = await phone(page, true, '', {
    recordings: { recordings: [meeting, waiting], devices: [{ fingerprint: 'fp', name: 'Laptop' }] },
    recording: { ...meeting, text: '', parts: [{ speaker: 'You', start: 1, text: 'Morning.' },
      { speaker: 'Speaker 2', start: 4, text: 'Ship it today?' }] },
  });
  const asked: [string, string][] = [];
  page.on('dialog', dialog => { asked.push([dialog.message(), dialog.defaultValue()]); void dialog.accept(''); });
  await more(page, 'Recordings');
  await expect(page.getByText('calls held in other apps')).toBeVisible();
  await expect(page.getByText('Old laptop does not sync recordings')).toBeVisible();
  await page.getByRole('textbox', { name: 'Recording title' }).fill('Planning');
  // Consent comes first.
  await expect(page.getByRole('button', { name: 'Start recording' })).toBeDisabled();
  await page.getByRole('checkbox', { name: /^Everyone in the room knows/ }).click();
  await page.getByRole('button', { name: 'Start recording' }).click();
  expect(asked).toEqual([['record', JSON.stringify({ title: 'Planning', consent: true })]]);
  await page.getByRole('listitem', { name: 'Standup' }).getByRole('button', { name: 'Transcript' }).click();
  await expect(page.getByRole('dialog', { name: 'Standup' })).toContainText('Speaker 2 (00:00:04): Ship it today?');
  expect(writes).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360);
});

/** The phone's schedule as read/schedule and read/schedule-alerts answer it: the desktop's shapes (T-q9ke4). */
function phoneSchedule(alerts: object[], upcoming: object[]) {
  const due = Math.floor(Date.now() / 1000);
  return {
    'schedule-alerts': { alerts: alerts.map(alert => ({ id: 'f1', entry_id: 'e1', kind: 'reminder', message: '', occurrence_at: due,
      fired_at: due, alerted_at: due, late: false, missed: false, ring: 1, repeats: false, when: 'today 10:00', outcome: {}, ...alert })),
      snooze_minutes: [5, 10, 30] },
    schedule: ({ view }: { view: string }) => {
      const entries = view === 'past' ? [] : upcoming.map(entry => ({ id: 'e2', kind: 'reminder', message: '', due_at: due + 3600,
        timezone: 'UTC', recurrence: null, repeat: '', when: 'today 11:00', workspace: 'default', payload: {}, status: 'scheduled',
        created_by: 'dashboard', created_at: due, updated_at: due, last_fired_at: null, snoozed_until: null, ended_at: null, alert: null,
        ...entry }));
      return { entries, next: null, total: entries.length };
    },
  };
}

test('a recording in progress stops natively and reminders are marked done locally', async ({ page }) => {
  const { writes } = await phone(page, true, '', {
    recordings: { recordings: [{ ...meeting, status: 'recording', transcript: false, speakers: [] }], devices: [] },
    ...phoneSchedule([{ title: 'Call the bank' }], [{ kind: 'timer', title: 'Tea', payload: { seconds: 3600 } }]),
  });
  const asked: string[] = [];
  page.on('dialog', dialog => { asked.push(dialog.message()); void dialog.accept(''); });
  await more(page, 'Recordings');
  await page.getByRole('button', { name: 'Stop recording' }).click();
  expect(asked).toEqual(['stop-recording']);
  await more(page, 'Reminders');
  await expect(page.getByRole('listitem', { name: 'Tea' })).toBeVisible();
  await page.getByRole('button', { name: 'Snooze Call the bank 10 minutes' }).click();
  await page.getByRole('button', { name: 'Done', exact: true }).click();
  await expect.poll(() => writes).toEqual([['reminder', { action: 'snooze', id: 'e1', minutes: 10 }], ['reminder', { action: 'done', id: 'e1' }]]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360);
});

test('reminders name the device that runs a synced job or question', async ({ page }) => {
  await phone(page, true, '', phoneSchedule(
    [{ kind: 'prompt', title: 'What did I do?', owned: false, owner_name: 'northgate', outcome: { chat: 'c1' } }],
    [{ kind: 'job', title: 'Learn', payload: { command: 'learn' }, owned: false, owner_name: 'northgate' }],
  ));
  await more(page, 'Reminders');
  const question = page.getByRole('listitem', { name: 'What did I do?' });
  await expect(question).toContainText('Answered in chat on northgate.');
  await expect(question.getByRole('button', { name: 'Open chat' })).toHaveCount(0);
  await expect(page.getByRole('listitem', { name: 'Learn' })).toContainText('runs on northgate');
});
