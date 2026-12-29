import { test, expect, type Page } from '@playwright/test';

// Reminders, timers and scheduled jobs (ADR 0158). Mirrors imprint/schedule_api.py:
// /api/schedule lists upcoming and past entries a page at a time, /alerts
// holds what rang, and done, snooze and cancel act on an entry.

const now = Date.now() / 1000;
const ID = (c: string) => c.repeat(32);
const entry = (over: Record<string, unknown>) => ({
  id: ID('a'), kind: 'reminder', title: 'call Dan', message: 'call Dan', due_at: now + 3600, timezone: 'Europe/Bucharest',
  recurrence: null, repeat: '', when: 'today 15:00', workspace: 'default', payload: {}, status: 'scheduled', created_by: 'chat',
  created_at: now - 60, updated_at: now - 60, last_fired_at: null, snoozed_until: null, ended_at: null, alert: null, ...over,
});
const alert = (over: Record<string, unknown>) => ({
  id: ID('f'), entry_id: ID('b'), kind: 'reminder', title: 'stand up', message: 'stand up', occurrence_at: now - 5, fired_at: now - 5,
  alerted_at: now - 5, late: false, missed: false, ring: 1, repeats: false, when: 'today 10:00', outcome: {}, ...over,
});

async function mockSchedule(page: Page, { upcoming = [] as object[], past = [] as object[], alerts = [] as object[] } = {}) {
  const state = { created: [] as Record<string, unknown>[], snoozed: [] as unknown[], done: [] as string[], cancelled: [] as string[], upcoming, past, alerts };
  await page.route('**/api/**', route => route.fulfill({ json: {} }));
  await page.route('**/api/stream', route => route.fulfill({ status: 204 }));
  await page.route('**/api/workspaces', route => route.fulfill({ json: { active: 'default', workspaces: ['default'] } }));
  await page.route('**/api/queue?**', route => route.fulfill({ json: { active: null, queued: [], recent: [] } }));
  await page.route('**/api/schedule?**', route => {
    const query = new URL(route.request().url()).searchParams;
    const list = query.get('view') === 'past' ? state.past : state.upcoming;
    if (query.get('before') === 'more') return route.fulfill({ json: { entries: list.slice(1), next: null, total: list.length } });
    const paged = query.get('view') === 'upcoming' && list.length > 2;
    return route.fulfill({ json: { entries: paged ? list.slice(0, 1) : list, next: paged ? 'more' : null, total: list.length } });
  });
  await page.route('**/api/schedule/alerts', route => route.fulfill({ json: { alerts: state.alerts, snooze_minutes: [5, 10, 30] } }));
  await page.route('**/api/schedule', async route => {
    const body = route.request().postDataJSON();
    state.created.push(body);
    if (body.kind === 'job' && body.payload?.command === 'wipe') return route.fulfill({ status: 400, json: { error: 'Only these jobs can be scheduled' } });
    const made = entry({ id: ID('c'), kind: body.kind, title: body.title || body.message || 'Timer 10m', message: body.message ?? '', created_by: 'dashboard',
      created_on: 'studio', creator_name: body.kind === 'reminder' ? 'Studio PC' : undefined,
      due_at: now + 600, payload: body.kind === 'timer' ? { seconds: 600 } : {} });
    state.upcoming = [...state.upcoming, made];
    await route.fulfill({ json: { ...made, note: '' } });
  });
  await page.route(/\/api\/schedule\/[a-f0-9]{32}\/(snooze|done|cancel)$/, async route => {
    const [id, action] = route.request().url().split('/').slice(-2);
    if (action === 'snooze') state.snoozed.push({ id, ...route.request().postDataJSON() });
    if (action === 'done') state.done.push(id);
    if (action === 'cancel') { state.cancelled.push(id); state.upcoming = state.upcoming.filter((e) => (e as { id: string }).id !== id); }
    if (action !== 'cancel') state.alerts = state.alerts.filter((a) => (a as { entry_id: string }).entry_id !== id);
    await route.fulfill({ json: entry({ id }) });
  });
  return state;
}

test('upcoming entries are grouped by day, a timer counts down, and more load by cursor', async ({ page }) => {
  await mockSchedule(page, { upcoming: [
    entry({ id: ID('1'), kind: 'timer', title: 'tea', message: '', due_at: now + 125, payload: { seconds: 300 } }),
    entry({ id: ID('2'), title: 'standup', repeat: 'Every weekday at 09:00', due_at: now + 8 * 86400, recurrence: { every: 'weekdays', time: '09:00' },
      created_on: 'phone', creator_name: 'Kitchen phone' }),
    entry({ id: ID('5'), title: 'water the wall', due_at: now + 8 * 86400 + 60, created_by: 'agent', agent: 'Brokk (codex)' }),
    entry({ id: ID('3'), kind: 'job', title: 'Re-index /code', payload: { command: 'refresh', dir: '/code' }, due_at: now + 9 * 86400 }),
  ], past: [
    entry({ id: ID('4'), status: 'done', due_at: now - 60, ended_at: now - 30, created_by: 'dashboard', created_on: 'phone', creator_name: 'Kitchen phone' }),
  ] });
  await page.goto('/reminders/');
  await expect(page.getByRole('link', { name: 'Reminders' })).toHaveAttribute('aria-current', 'page');
  const timer = page.getByRole('timer', { name: 'tea remaining' });
  await expect(timer).toHaveText(/^[12]:\d\d$/);
  const first = await timer.textContent();
  await expect(timer).not.toHaveText(first!);
  await page.getByRole('button', { name: 'Show more' }).click();
  await expect(page.getByRole('listitem', { name: 'standup' })).toContainText('Every weekday at 09:00 · from chat on Kitchen phone');
  await expect(page.getByRole('listitem', { name: 'water the wall' })).toContainText('· set by Brokk (codex)');
  await expect(page.getByRole('heading', { name: 'Later' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Past' }).getByRole('listitem', { name: 'call Dan' })).toContainText('from dashboard on Kitchen phone');
});

test('a reminder is created on the page with the viewer’s time zone, and cancelled', async ({ page }) => {
  const state = await mockSchedule(page);
  await page.goto('/reminders/');
  await expect(page.getByText('Nothing scheduled')).toBeVisible();
  await page.getByRole('button', { name: 'New' }).click();
  await page.getByRole('textbox', { name: 'Message' }).fill('water plants');
  await page.getByRole('combobox', { name: 'When' }).selectOption('at');
  await page.getByLabel('Date and time').fill('2030-01-02T10:00');
  await page.getByRole('combobox', { name: 'Repeat' }).selectOption('weekly');
  await page.getByRole('button', { name: 'Mon' }).click();
  await page.getByRole('button', { name: 'Thu' }).click();
  await page.getByRole('button', { name: 'Set', exact: true }).click();
  await expect.poll(() => state.created).toEqual([{
    kind: 'reminder', title: '', message: 'water plants', at: '2030-01-02T10:00', recurrence: 'weekly:mon,thu',
    timezone: await page.evaluate(() => Intl.DateTimeFormat().resolvedOptions().timeZone),
  }]);
  const row = page.getByRole('listitem', { name: 'water plants' });
  await expect(row).toBeVisible();
  await expect(row).toContainText('from dashboard on Studio PC');
  await row.getByRole('button', { name: 'Cancel water plants' }).click();
  await expect.poll(() => state.cancelled).toEqual([ID('c')]);
  await expect(row).toHaveCount(0);
});

test('renaming a timer keeps its deadline, and a new duration starts it again', async ({ page }) => {
  const timer = entry({ id: ID('1'), kind: 'timer', title: 'tea', message: '', due_at: now + 1200, payload: { seconds: 5400 } });
  await mockSchedule(page, { upcoming: [timer] });
  const changes: unknown[] = [];
  await page.route(/\/api\/schedule\/[a-f0-9]{32}$/, async route => {
    if (route.request().method() !== 'PATCH') return route.fallback();
    const body = route.request().postDataJSON();
    changes.push(body);
    await route.fulfill({ json: { ...timer, title: body.title } });
  });
  const timezone = await page.evaluate(() => Intl.DateTimeFormat().resolvedOptions().timeZone);
  await page.goto('/reminders/');
  await page.getByRole('button', { name: 'Edit tea' }).click();
  let dialog = page.getByRole('dialog', { name: 'Edit timer' });
  // The editor shows the timer's own length, not New's 10m.
  await expect(dialog.getByRole('textbox', { name: 'Duration' })).toHaveValue('1h30m');
  await dialog.getByRole('textbox', { name: 'Title' }).fill('green tea');
  await dialog.getByRole('button', { name: 'Save', exact: true }).click();
  // No `in`: sending one would start the timer again from now.
  await expect.poll(() => changes).toEqual([{ title: 'green tea', timezone }]);
  await expect(dialog).toHaveCount(0);
  await page.getByRole('button', { name: 'Edit tea' }).click();
  dialog = page.getByRole('dialog', { name: 'Edit timer' });
  await dialog.getByRole('textbox', { name: 'Duration' }).fill('40m');
  await dialog.getByRole('button', { name: 'Save', exact: true }).click();
  await expect.poll(() => changes).toEqual([{ title: 'green tea', timezone }, { title: 'tea', in: '40m', timezone }]);
});

test('every change carries the dashboard’s secret', async ({ page }) => {
  await mockSchedule(page, {
    upcoming: [entry({ id: ID('1') })],
    alerts: [alert({}), alert({ id: ID('e'), entry_id: ID('2'), title: 'stretch' })],
  });
  const sent: [string, string | undefined][] = [];
  page.on('request', request => {
    const url = new URL(request.url());
    if (request.method() !== 'GET' && url.pathname.startsWith('/api/schedule')) {
      sent.push([`${request.method()} ${url.pathname.split('/').at(-1)}`, request.headers()['x-imprint-dashboard']]);
    }
  });
  await page.route(/\/api\/schedule\/[a-f0-9]{32}$/, route => route.fulfill({ json: entry({ id: ID('1') }) }));
  await page.goto('/reminders/#dashboard=unlock');
  await page.getByRole('button', { name: 'Edit call Dan' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.getByRole('button', { name: 'Cancel call Dan' }).click();
  await page.getByRole('button', { name: 'Snooze stretch 5 minutes' }).click();
  await page.getByRole('region', { name: 'Now' }).getByRole('listitem', { name: 'stand up' }).getByRole('button', { name: 'Done' }).click();
  await page.getByRole('button', { name: 'New' }).click();
  await page.getByRole('textbox', { name: 'Message' }).fill('water plants');
  await page.getByRole('button', { name: 'Set', exact: true }).click();
  await expect.poll(() => sent.toSorted()).toEqual([
    [`PATCH ${ID('1')}`, 'unlock'], ['POST cancel', 'unlock'], ['POST done', 'unlock'], ['POST schedule', 'unlock'], ['POST snooze', 'unlock'],
  ]);
});

test('a page opened without the secret shows what rang and says why it cannot put it away', async ({ page }) => {
  await mockSchedule(page, { upcoming: [entry({ id: ID('1') })], alerts: [alert({})] });
  await page.route(/\/api\/schedule(\/[a-f0-9]{32}(\/\w+)?)?$/, route => route.request().method() === 'GET' ? route.fallback()
    : route.fulfill({ status: 403, json: { detail: 'Only the person\'s dashboard may do this' } }));
  const closed = 'This page can only read. Reopen the dashboard from the desktop app or run istaryo ui open.';
  const toasts = page.locator('[data-sonner-toast]');
  await page.goto('/reminders/');
  await expect(page.getByRole('listitem', { name: 'call Dan' })).toBeVisible();
  await toasts.filter({ hasText: 'Reminder: stand up' }).getByRole('button', { name: 'Done' }).click();
  await expect(toasts.filter({ hasText: 'Could not mark it done' })).toContainText(closed);
  await page.getByRole('button', { name: 'Cancel call Dan' }).click();
  await expect(toasts.filter({ hasText: 'Could not cancel it' })).toContainText(closed);
  await page.getByRole('button', { name: 'New' }).click();
  await page.getByRole('textbox', { name: 'Message' }).fill('water plants');
  await page.getByRole('button', { name: 'Set', exact: true }).click();
  await expect(page.getByRole('dialog').getByRole('alert')).toHaveText(closed);
});

test('a refused job shows why and keeps the form open', async ({ page }) => {
  await mockSchedule(page);
  await page.route('**/api/schedule', route => route.fulfill({ status: 400, json: { error: '/elsewhere is not an approved folder of workspace \'default\'' } }));
  await page.goto('/reminders/');
  await page.getByRole('button', { name: 'New' }).click();
  await page.getByRole('combobox', { name: 'Kind' }).selectOption('job');
  await page.getByRole('combobox', { name: 'Job' }).selectOption('ingest');
  await page.getByRole('textbox', { name: 'Folder' }).fill('/elsewhere');
  await page.getByRole('button', { name: 'Set', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('not an approved folder');
  await expect(page.getByRole('dialog')).toBeVisible();
});

test('a job or question another device runs names that device', async ({ page }) => {
  await mockSchedule(page, {
    upcoming: [entry({ id: ID('4'), kind: 'job', title: 'Learn', payload: { command: 'learn' }, owned: false, owner_name: 'northgate' })],
    alerts: [
      alert({ id: ID('e'), entry_id: ID('5'), kind: 'prompt', title: 'What did I do?', message: '', owned: false, owner_name: 'northgate', outcome: { chat: 'c1' } }),
      alert({ id: ID('d'), entry_id: ID('6'), kind: 'job', title: 'Refresh', message: '', owned: false, owner_name: 'northgate', missed: true }),
    ],
  });
  await page.goto('/reminders/');
  await expect(page.getByRole('listitem', { name: 'Learn' })).toContainText('runs on northgate');
  const question = page.getByRole('listitem', { name: 'What did I do?' });
  await expect(question).toContainText('Answered in chat on northgate.');
  await expect(question.getByRole('button', { name: 'Open chat' })).toHaveCount(0);
  await expect(page.getByRole('listitem', { name: 'Refresh' })).toContainText('Runs on northgate.');
});

test('what an agent set says so when it rings', async ({ page }) => {
  await mockSchedule(page, { alerts: [alert({ agent: 'Brokk (codex)' })] });
  await page.goto('/reminders/');
  await expect(page.locator('[data-sonner-toast]').filter({ hasText: 'Reminder: stand up' })).toContainText('Set by Brokk (codex).');
  await expect(page.getByRole('listitem', { name: 'stand up' })).toContainText('Set by Brokk (codex).');
});

test('a reminder that rings shows a toast on any page with snooze choices and Done', async ({ page }) => {
  const state = await mockSchedule(page, { alerts: [alert({})] });
  await page.goto('/search/');
  const toast = page.locator('[data-sonner-toast]').filter({ hasText: 'Reminder: stand up' });
  await expect(toast).toBeVisible();
  await toast.getByRole('button', { name: 'Snooze 10 minutes' }).click();
  await expect.poll(() => state.snoozed).toEqual([{ id: ID('b'), minutes: 10 }]);
  await expect(toast).toHaveCount(0);
  // Snoozed, it rings again: a new toast, which Done puts away.
  state.alerts = [alert({ ring: 2 })];
  await expect(toast).toBeVisible({ timeout: 10_000 });
  await toast.getByRole('button', { name: 'Done' }).click();
  await expect.poll(() => state.done).toEqual([ID('b')]);
});

test('the Now section offers what each alert can do; a question opens its chat', async ({ page }) => {
  const state = await mockSchedule(page, { alerts: [
    alert({ id: ID('d'), entry_id: ID('e'), kind: 'prompt', title: 'Summarize yesterday', outcome: { chat: 'chat-1' } }),
  ] });
  await page.goto('/reminders/');
  const row = page.getByRole('region', { name: 'Now' }).getByRole('listitem', { name: 'Summarize yesterday' });
  await expect(row).toContainText('The answer is in a new chat.');
  await expect(row.getByRole('button', { name: /Snooze/ })).toHaveCount(0);
  await row.getByRole('button', { name: 'Open chat' }).click();
  await expect(page).toHaveURL(/\/chat\/$/);
  expect(await page.evaluate(() => localStorage.getItem('imprint.chat.last'))).toBe('chat-1');
  await expect.poll(() => state.done).toContain(ID('e'));
});
