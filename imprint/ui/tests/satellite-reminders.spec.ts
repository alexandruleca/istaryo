import { expect, test, type Page } from '@playwright/test';
import { fakePhone } from './phone-fixtures';
import { expectTouchTargets } from './satellite-fixtures';

// Ranyar's Reminders on the desktop Reminders page's body (T-q9ke4): the
// desktop's Now section, day groups, kind and status badges and its editor over
// the phone's own schedule. read/schedule and read/schedule-alerts answer as the
// desktop's /api/schedule and /api/schedule/alerts do; change/reminder sets,
// changes, snoozes, finishes and cancels through imprint.schedule on the phone,
// which rings it with its own alarm (tests/test_android_satellite.py). Nothing on
// the phone page asks a laptop's /api.

const SIZES = { landscape: { width: 1500, height: 900 }, phone: { width: 412, height: 915 } } as const;
/** Monday 21 December 2026, 09:00 on the browser's clock: the day groups are counted from it. */
const NOW = new Date(2026, 11, 21, 9, 0);
const at = (day: number, hour: number, minute = 0) => Math.floor(new Date(2026, 11, day, hour, minute).getTime() / 1000);
const ID = (c: string) => c.repeat(32);
const UNNAMED_DEVICE = 'abcdef0123456789'.repeat(4);

type Entry = { id: string; due_at: number; [field: string]: unknown };
const entry = (over: Record<string, unknown>): Entry => ({
  id: ID('a'), kind: 'reminder', title: 'Call the bank', message: 'About the new card', due_at: at(21, 17, 30), timezone: 'Europe/Bucharest',
  recurrence: null, repeat: '', when: 'today 17:30', workspace: 'default', payload: {}, status: 'scheduled', created_by: 'dashboard',
  created_at: at(20, 12), updated_at: at(20, 12), last_fired_at: null, snoozed_until: null, ended_at: null, alert: null,
  owned: true, owner_name: '', created_on: 'phone', creator_name: (over.kind ?? 'reminder') === 'reminder' ? 'Kitchen phone' : undefined, ...over,
});
/** What is coming up on the phone: its own and its laptops', synced (ADR 0515). */
const UPCOMING = [
  entry({ id: ID('1'), kind: 'timer', title: 'Tea', message: '', due_at: at(21, 9, 25), payload: { seconds: 1500 } }),
  entry({ id: ID('2') }),
  entry({ id: ID('3'), title: 'Standup', message: 'Standup', due_at: at(22, 9), recurrence: { every: 'weekdays', time: '09:00' },
    repeat: 'Every weekday at 09:00', created_by: 'voice', created_on: 'studio', creator_name: 'Studio PC' }),
  entry({ id: ID('4'), title: 'Water the plants', message: 'Water the plants', due_at: at(24, 18), created_by: 'chat' }),
  entry({ id: ID('5'), kind: 'prompt', title: 'Summarize the week', message: '', due_at: at(28, 8), payload: { question: 'Summarize the week' },
    owned: false, owner_name: 'Studio PC', created_on: 'studio' }),
  entry({ id: ID('6'), kind: 'job', title: 'Re-index /home/me/code', message: '', due_at: at(29, 3), payload: { command: 'refresh', dir: '/home/me/code' },
    recurrence: { every: 'daily', time: '03:00' }, repeat: 'Every day at 03:00', owned: false, owner_name: 'Studio PC', created_on: 'studio' }),
];
const PAST = [
  entry({ id: ID('7'), title: 'Pay rent', message: 'Pay rent', due_at: at(20, 10), status: 'done', last_fired_at: at(20, 10), ended_at: at(20, 10, 5),
    updated_at: at(20, 10, 5), created_on: UNNAMED_DEVICE, creator_name: UNNAMED_DEVICE }),
  entry({ id: ID('8'), kind: 'prompt', title: 'What did I do?', message: '', due_at: at(19, 20), status: 'missed', payload: { question: 'What did I do?' },
    ended_at: at(19, 20), updated_at: at(19, 20), owned: false, owner_name: 'Studio PC' }),
];
/** An alert that rang on the phone and waits. */
const ALERTS = [{
  id: ID('f'), entry_id: ID('9'), kind: 'reminder', title: 'Stretch', message: 'Stand up and stretch', occurrence_at: at(21, 8, 55),
  fired_at: at(21, 8, 55), alerted_at: at(21, 8, 55), late: false, missed: false, ring: 1, repeats: false, when: 'today 08:55', outcome: {},
  owned: true, owner_name: '',
}];

/** The phone's schedule as the fake answers it, changed by change/reminder as imprint.schedule would. */
function schedule() {
  const state = { upcoming: [...UPCOMING], past: [...PAST], alerts: [...ALERTS] };
  const page = (list: object[]) => ({ entries: list, next: null, total: list.length });
  const views = {
    schedule: ({ view }: { view: string }) => page(view === 'past' ? state.past : state.upcoming),
    'schedule-alerts': () => ({ alerts: state.alerts, snooze_minutes: [5, 10, 30] }),
    reminder: (body: { action: string; id?: string; entry?: Record<string, string>; changes?: Record<string, string> }) => {
      if (body.action === 'create') {
        const made = entry({ id: ID('c'), title: body.entry!.title || body.entry!.message, message: body.entry!.message, due_at: at(22, 18),
          recurrence: { every: 'weekly', days: [0, 3], time: '18:00' }, repeat: 'Every Mon, Thu at 18:00', when: 'tomorrow, Tue 22 Dec 18:00' });
        state.upcoming = [...state.upcoming, made].sort((a, b) => a.due_at - b.due_at);
        return { ...made, note: '' };
      }
      const current = state.upcoming.find(e => e.id === body.id)!;
      if (body.action === 'update') {
        const changed = { ...current, title: body.changes!.title, message: body.changes!.message, due_at: at(23, 11), when: 'Wed 23 Dec 11:00' };
        state.upcoming = state.upcoming.map(e => e.id === body.id ? changed : e).sort((a, b) => a.due_at - b.due_at);
        return changed;
      }
      if (body.action === 'cancel') {
        state.upcoming = state.upcoming.filter(e => e.id !== body.id);
        state.past = [{ ...current, status: 'cancelled', ended_at: at(21, 9), updated_at: at(21, 9) }, ...state.past];
        return state.past[0];
      }
      state.alerts = state.alerts.filter(a => a.entry_id !== body.id);
      return entry({ id: body.id });
    },
  };
  return { state, views };
}

async function open(page: Page) {
  await page.clock.setFixedTime(NOW);
  const phone = schedule();
  const views: Record<string, unknown> = {
    status: { pairs: [{ name: 'Studio PC', workspace: 'team', last: at(21, 8, 50), error: '', active: false }], pairing: {}, push: null },
    live: [], needs: [], home: { device: 'Studio PC', cloud: null, keeps: true }, chats: { device: 'Studio PC', home: [], phone: [] },
    shares: [], artifacts: [], ...phone.views,
  };
  const fake = await fakePhone(page, views);
  await page.goto('/satellite/#dashboard=unlock');
  await expect(page.getByRole('heading', { name: page.viewportSize()!.width >= 768 ? 'Home' : 'Ranyar', level: 1 })).toBeVisible();
  if (page.viewportSize()!.width >= 1024) {
    await page.getByRole('complementary').getByRole('button', { name: /^Reminders(,|$)/ }).click();
  } else {
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'More', exact: true }).click();
    await page.getByRole('navigation', { name: 'More pages' }).getByRole('button', { name: /^Reminders(,|$)/ }).click();
  }
  await expect(page.getByRole('heading', { name: /^Reminders ?\d*$/, level: 1 })).toBeVisible();
  return { ...fake, state: phone.state };
}

/** One day's group of what is coming up: its heading and its card. */
const group = (page: Page, day: string) =>
  page.getByRole('region', { name: 'Upcoming' }).getByRole('heading', { name: day, level: 3 }).locator('xpath=..');
const zone = (page: Page) => page.evaluate(() => Intl.DateTimeFormat().resolvedOptions().timeZone);

for (const [size, viewport] of Object.entries(SIZES)) {
  test.describe(`Reminders at ${size} size`, () => {
    test.use({ viewport, hasTouch: true });

    test('the desktop\'s Now, day groups and badges show the phone\'s reminders', async ({ page }) => {
      const phone = await open(page);
      if (size === 'landscape') await expect(page.getByRole('heading', { name: 'Reminders 6', level: 1 })).toBeVisible();
      // What rang, with the desktop's snooze choices and Done.
      const stretch = page.getByRole('region', { name: 'Now' }).getByRole('listitem', { name: 'Stretch' });
      await expect(stretch).toContainText('Stand up and stretch');
      await expect(stretch.getByRole('button')).toHaveText(['5 min', '10 min', '30 min', 'Done']);

      const upcoming = page.getByRole('region', { name: 'Upcoming' });
      await expect(upcoming.getByRole('heading', { level: 3 })).toHaveText(['Today', 'Tomorrow', 'This week', 'Later']);
      const tea = upcoming.getByRole('listitem', { name: 'Tea' });
      await expect(tea.getByText('Timer', { exact: true })).toBeVisible();
      await expect(tea.getByRole('timer', { name: 'Tea remaining' })).toHaveText('25:00');
      const bank = upcoming.getByRole('listitem', { name: 'Call the bank' });
      await expect(bank.getByText('Reminder', { exact: true })).toBeVisible();
      await expect(bank).toContainText('About the new card');
      await expect(bank).toContainText('from dashboard on Kitchen phone');
      await expect(upcoming.getByRole('listitem', { name: 'Standup' })).toContainText('Every weekday at 09:00 · from voice on Studio PC');
      await expect(upcoming.getByRole('listitem', { name: 'Water the plants' })).toContainText('from chat on Kitchen phone');
      // A laptop's question and job name the laptop that runs them; a job is changed on a laptop.
      const question = upcoming.getByRole('listitem', { name: 'Summarize the week' });
      await expect(question.getByText('Question', { exact: true })).toBeVisible();
      await expect(question).toContainText('answered on Studio PC');
      await expect(question.getByRole('button', { name: 'Edit Summarize the week' })).toBeVisible();
      const job = upcoming.getByRole('listitem', { name: 'Re-index /home/me/code' });
      await expect(job.getByText('Job', { exact: true })).toBeVisible();
      await expect(job).toContainText('runs on Studio PC');
      await expect(job.getByRole('button', { name: /^Edit/ })).toHaveCount(0);
      await expect(job.getByRole('button', { name: 'Cancel Re-index /home/me/code' })).toBeVisible();

      const past = page.getByRole('region', { name: 'Past' });
      await expect(past.getByRole('listitem', { name: 'Pay rent' }).getByText('Done', { exact: true })).toBeVisible();
      await expect(past.getByRole('listitem', { name: 'Pay rent' })).toContainText(`from dashboard on ${UNNAMED_DEVICE}`);
      await expect(past.getByRole('listitem', { name: 'What did I do?' }).getByText('Missed', { exact: true })).toBeVisible();
      await expect(past.getByRole('button')).toHaveCount(0);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(viewport.width);
      expect(phone.writes).toEqual([]);
      expect(phone.laptop).toEqual([]);
    });

    test('New sets a reminder through the phone\'s schedule with the desktop\'s editor', async ({ page }) => {
      const phone = await open(page);
      await page.getByRole('button', { name: 'New', exact: true }).click();
      const dialog = page.getByRole('dialog', { name: 'New reminder' });
      // The editor opens in a portal outside the page frame, with the frame's 44 px controls (ADR 0559).
      await expectTouchTargets(dialog);
      // A job needs the queue and a question a laptop's chat: the phone sets reminders and timers.
      await expect(dialog.getByRole('combobox', { name: 'Kind' }).getByRole('option')).toHaveText(['Reminder', 'Timer']);
      await dialog.getByRole('textbox', { name: 'Message' }).fill('Book the dentist');
      await dialog.getByRole('combobox', { name: 'When' }).selectOption('at');
      await dialog.getByLabel('Date and time').fill('2026-12-22T18:00');
      await dialog.getByRole('combobox', { name: 'Repeat' }).selectOption('weekly');
      await expectTouchTargets(dialog);
      await dialog.getByRole('button', { name: 'Mon' }).click();
      await dialog.getByRole('button', { name: 'Thu' }).click();
      await dialog.getByRole('button', { name: 'Set', exact: true }).click();
      await expect.poll(() => phone.writes).toEqual([['reminder', { action: 'create', entry: {
        kind: 'reminder', title: '', message: 'Book the dentist', at: '2026-12-22T18:00', recurrence: 'weekly:mon,thu', timezone: await zone(page),
      } }]]);
      await expect(dialog).toHaveCount(0);
      await expect(page.getByText('Reminder set')).toBeVisible();
      // The list reads the phone's schedule again: the new reminder is tomorrow's.
      const tomorrow = group(page, 'Tomorrow');
      await expect(tomorrow.getByRole('listitem', { name: 'Book the dentist' })).toContainText('Every Mon, Thu at 18:00 · from dashboard on Kitchen phone');
      if (size === 'landscape') await expect(page.getByRole('heading', { name: 'Reminders 7', level: 1 })).toBeVisible();
      expect(phone.laptop).toEqual([]);
    });

    test('Edit changes a reminder through the phone\'s schedule with the desktop\'s editor', async ({ page }) => {
      const phone = await open(page);
      await page.getByRole('button', { name: 'Edit Call the bank' }).click();
      const dialog = page.getByRole('dialog', { name: 'Edit reminder' });
      await expect(dialog.getByRole('combobox', { name: 'Kind' })).toHaveCount(0);
      await expect(dialog.getByRole('textbox', { name: 'Message' })).toHaveValue('About the new card');
      await expect(dialog.getByRole('combobox', { name: 'When' })).toHaveValue('at');
      await dialog.getByRole('textbox', { name: 'Message' }).fill('Ask about the card limit');
      await dialog.getByLabel('Date and time').fill('2026-12-23T11:00');
      await dialog.getByRole('button', { name: 'Save', exact: true }).click();
      await expect.poll(() => phone.writes).toEqual([['reminder', { action: 'update', id: ID('2'), changes: {
        title: 'Call the bank', at: '2026-12-23T11:00', timezone: await zone(page), recurrence: 'none', message: 'Ask about the card limit',
      } }]]);
      await expect(dialog).toHaveCount(0);
      await expect(page.getByText('Reminder changed')).toBeVisible();
      // Read again, in the phone's order: it moved from Today to This week.
      await expect(page.getByRole('region', { name: 'Upcoming' }).getByRole('heading', { level: 3 })).toHaveText(['Today', 'Tomorrow', 'This week', 'Later']);
      const week = group(page, 'This week').getByRole('listitem');
      await expect(week).toHaveCount(2);
      await expect(week.first()).toHaveAccessibleName('Call the bank');
      await expect(week.first()).toContainText('Ask about the card limit');
      expect(phone.laptop).toEqual([]);
    });
  });
}

test.describe('Reminders on a tablet', () => {
  test.use({ viewport: SIZES.landscape, hasTouch: true });

  test('an edit that leaves the time alone sends none, so a running timer keeps its deadline', async ({ page }) => {
    const phone = await open(page);
    const timezone = await zone(page);
    await page.getByRole('button', { name: 'Edit Tea' }).click();
    let dialog = page.getByRole('dialog', { name: 'Edit timer' });
    await expect(dialog.getByRole('textbox', { name: 'Duration' })).toHaveValue('25m');
    await dialog.getByRole('textbox', { name: 'Title' }).fill('Green tea');
    await dialog.getByRole('button', { name: 'Save', exact: true }).click();
    await expect.poll(() => phone.writes).toEqual([['reminder', { action: 'update', id: ID('1'), changes: { title: 'Green tea', timezone } }]]);
    await expect(dialog).toHaveCount(0);
    // A reminder's message changed and its time left alone: no `at`, which would drop its seconds.
    await page.getByRole('button', { name: 'Edit Water the plants' }).click();
    dialog = page.getByRole('dialog', { name: 'Edit reminder' });
    await dialog.getByRole('textbox', { name: 'Message' }).fill('Water the plants and the herbs');
    await dialog.getByRole('button', { name: 'Save', exact: true }).click();
    await expect.poll(() => phone.writes.length).toBe(2);
    expect(phone.writes[1]).toEqual(['reminder', { action: 'update', id: ID('4'), changes: {
      title: 'Water the plants', timezone, recurrence: 'none', message: 'Water the plants and the herbs',
    } }]);
    expect(phone.laptop).toEqual([]);
  });

  test('Snooze, Done and Cancel act on the phone\'s schedule', async ({ page }) => {
    const phone = await open(page);
    const now = page.getByRole('region', { name: 'Now' });
    await now.getByRole('button', { name: 'Snooze Stretch 30 minutes' }).click();
    await expect.poll(() => phone.writes).toEqual([['reminder', { action: 'snooze', id: ID('9'), minutes: 30 }]]);
    // Read again after the write: the snoozed alert waits no more.
    await expect(now).toHaveCount(0);
    phone.state.alerts = [...ALERTS];
    await expect(now.getByRole('listitem', { name: 'Stretch' })).toBeVisible({ timeout: 10_000 });
    await now.getByRole('button', { name: 'Done', exact: true }).click();
    await expect.poll(() => phone.writes.length).toBe(2);
    expect(phone.writes[1]).toEqual(['reminder', { action: 'done', id: ID('9') }]);
    await expect(now).toHaveCount(0);

    await page.getByRole('button', { name: 'Cancel Water the plants' }).click();
    await expect.poll(() => phone.writes.length).toBe(3);
    expect(phone.writes[2]).toEqual(['reminder', { action: 'cancel', id: ID('4') }]);
    await expect(page.getByRole('region', { name: 'Upcoming' }).getByRole('listitem', { name: 'Water the plants' })).toHaveCount(0);
    await expect(page.getByRole('region', { name: 'Past' }).getByRole('listitem', { name: 'Water the plants' }).getByText('Cancelled', { exact: true }))
      .toBeVisible();
    await expect(page.getByRole('heading', { name: 'Reminders 5', level: 1 })).toBeVisible();
    expect(phone.laptop).toEqual([]);
  });

  test('a refusal from the phone keeps the editor open with its reason', async ({ page }) => {
    const phone = await open(page);
    await page.route('**/api/satellite/change/reminder', route => route.fulfill({ status: 400, json: { error: 'Say when: a time (at) or a duration (in).' } }));
    await page.getByRole('button', { name: 'New', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'New reminder' });
    await dialog.getByRole('textbox', { name: 'Message' }).fill('Book the dentist');
    await dialog.getByRole('textbox', { name: 'From now' }).fill('');
    await dialog.getByRole('button', { name: 'Set', exact: true }).click();
    await expect(dialog.getByRole('alert')).toHaveText('Say when: a time (at) or a duration (in).');
    await expect(dialog).toBeVisible();
    expect(phone.laptop).toEqual([]);
  });
});
