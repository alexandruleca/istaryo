import { expect, test, type Page } from '@playwright/test';
import { NotesApi, NOTES, NOW, stored } from './notes-fixtures';
import { androidBack, dictation, expectPageFrame } from './satellite-fixtures';

test.use({ locale: 'en-GB', timezoneId: 'Europe/Bucharest', hasTouch: true, viewport: { width: 1500, height: 900 } });

const list = (page: Page) => page.getByRole('navigation', { name: 'Notes', exact: true });
const text = (page: Page) => page.getByRole('textbox', { name: 'Note', exact: true });
const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
const saved = async (page: Page) => {
  await page.clock.runFor(1000);
  await expect(page.getByTestId('note-saved')).toContainText('Saved');
};

async function open(page: Page, api = new NotesApi(NOTES())) {
  const pair = { name: 'Laptop', workspace: 'team', last: NOW.getTime() / 1000 - 60, active: false, error: '' };
  const calls: { op: string; body: Record<string, unknown> }[] = [];
  await page.route('**/api/**', async route => {
    const req = route.request(), path = new URL(req.url()).pathname;
    expect(path).toMatch(/^\/api\/satellite\//);
    expect(req.headers()['x-imprint-dashboard']).toBe('unlock');
    expect(req.method()).toBe('POST');
    if (path.startsWith('/api/satellite/note/')) {
      expect(req.headers()['content-type']).toContain('application/json');
      calls.push({ op: path.split('/').pop()!, body: req.postDataJSON() });
      return api.answerSatellite(route);
    }
    const status = { pairs: [pair], pairing: {} };
    return route.fulfill({ json: path.endsWith('/status') ? status : [] });
  });
  await page.clock.install({ time: NOW });
  await page.goto('/satellite/#dashboard=unlock');
  await button(page, 'Notes').tap();
  await expect(list(page)).toBeVisible();
  await expectPageFrame(page, 'Notes', Infinity);
  // Measure the whole pane, including the Trash row below the scrolling list.
  await fillsPage(page, 'notes-list');
  return { api, pair, sent: (op: string) => calls.filter(c => c.op === op).map(c => c.body) };
}

async function fillsPage(page: Page, part: 'notes-list' | 'note-bar') {
  const pane = page.locator(`[data-tour="${part}"]`);
  await expect.poll(() => pane.evaluate(el => Math.abs(
    document.getElementById('satellite-page')!.getBoundingClientRect().bottom - el.getBoundingClientRect().bottom,
  ))).toBeLessThan(2);
}

async function fits(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(page.viewportSize()!.width);
  const small = await page.locator('button, select, summary, textarea, input:not([type=checkbox]):not([type=radio]):not([aria-hidden=true]), [role=tab]')
    .evaluateAll(items => items.filter(item => {
      const { width, height } = item.getBoundingClientRect();
      return width && height && getComputedStyle(item).visibility !== 'hidden' && (width < 43.5 || height < 43.5);
    }).map(item => item.outerHTML.slice(0, 160)));
  expect(small).toEqual([]);
}

test('landscape opens the newest note beside the searchable, filterable list and saves only the edit', async ({ page }) => {
  const { api, sent } = await open(page);
  await expect(text(page)).toHaveValue(api.get('tour').body);
  const left = (await list(page).boundingBox())!;
  await fillsPage(page, 'note-bar');
  expect(left.x + left.width).toBeLessThanOrEqual((await text(page).boundingBox())!.x);
  await fits(page);
  await text(page).fill('Ask about the spare belts');
  await saved(page);
  expect(sent('save')).toEqual([{ id: 'tour', revision: 4, body: 'Ask about the spare belts' }]);
  const find = page.getByRole('searchbox', { name: 'Find a note' });
  await find.fill('  garage ');
  await page.clock.runFor(300);
  await expect(list(page).getByRole('button')).toHaveText([/Van service/]);
  await find.fill('');
  await page.clock.runFor(300);
  await page.getByRole('combobox', { name: 'Show a project' }).tap();
  await page.getByRole('option', { name: 'bookworm 1' }).tap();
  await expect(list(page).getByRole('button')).toHaveText([/Weak passwords/]);
  await page.getByRole('combobox', { name: 'Project', exact: true }).tap();
  await expect(page.getByRole('option')).toHaveText(['bookworm', 'notes', 'woodshop']);
  await page.getByRole('option', { name: 'bookworm' }).tap();
  await expect(list(page).getByRole('button')).toHaveCount(2);
  expect(sent('pick')).toEqual([{ id: 'tour', project: 'bookworm' }]);
  expect(new URL(page.url()).search).toBe('');
});

test('versions open beside the text, and both a version and a trashed note can be restored', async ({ page }) => {
  const { sent } = await open(page);
  await button(page, 'Versions').tap();
  const versions = page.getByRole('complementary', { name: 'Versions' });
  await versions.getByRole('button', { name: /Yesterday/ }).tap();
  const older = page.getByTestId('note-version');
  await expect(older).toHaveText('bench, band saw');
  expect((await versions.boundingBox())!.x).toBeGreaterThan((await older.boundingBox())!.x);
  await fits(page);
  await button(page, 'Restore').tap();
  await expect(text(page)).toHaveValue('bench, band saw');
  expect(sent('restore-version')).toEqual([{ id: 'tour', revision: 4, number: 1 }]);
  await button(page, 'More').tap();
  await page.getByRole('menuitem', { name: 'Move to Trash' }).tap();
  await page.getByRole('button', { name: /^Trash 2/ }).tap();
  const trash = page.getByRole('navigation', { name: 'Trash' });
  await expect(trash.getByRole('button').first()).toContainText('bench, band saw');
  await button(page, 'Restore').tap();
  await expect(list(page)).toContainText('bench, band saw');
  await expect(text(page)).toHaveValue('bench, band saw');
  expect(sent('restore')).toEqual([{ id: 'tour' }]);
});

test('a reachable Notes model offers Summarize and Tidy up, with the original words kept', async ({ page }) => {
  const { api, pair, sent } = await open(page);
  const original = api.get('tour').body;
  await button(page, 'Summarize').tap();
  await expect(page.getByRole('region', { name: 'Summary' })).toContainText('A walk through the workshop');
  await button(page, 'Tidy up').tap();
  await expect(text(page)).toHaveValue(original + '.');
  await button(page, 'Bring back my words').tap();
  await expect(text(page)).toHaveValue(original);
  expect([sent('summarize'), sent('tidy')]).toEqual([[{ id: 'tour' }], [{ id: 'tour', revision: 4 }]]);
  api.model = false;
  pair.last++;
  await page.clock.runFor(2500);
  await expect(button(page, 'Summarize')).toHaveCount(0);
  await expect(button(page, 'Tidy up')).toHaveCount(0);
});

for (const viewport of [{ width: 900, height: 1500 }, { width: 412, height: 915 }]) {
  test.describe('at ' + viewport.width + ' px', () => {
    test.use({ viewport });

    test('Back to the list stops Android dictation and keeps its last words', async ({ page }) => {
      const { api } = await open(page, new NotesApi([stored({ id: 'errands', body: 'Today' })]));
      const host = dictation(page);
      await list(page).getByRole('button', { name: /Today/ }).tap();
      // The cursor stays where it is as the text loads, so place it after that.
      await expect(text(page)).toHaveValue('Today');
      await text(page).press('End');
      await button(page, 'Start dictation').tap();
      await host.listening();
      await fits(page);
      await button(page, 'Back to the list').tap();
      await expect(list(page)).toBeVisible();
      await expect.poll(() => host.stopped).toEqual(host.started);
      await host.say('buy oil');
      await host.end();
      await page.clock.runFor(1000);
      await expect.poll(() => api.get('errands').body).toBe('Today buy oil');
    });

    test('a tap opens the editor and Back returns to the list', async ({ page }) => {
      const { api } = await open(page);
      const row = list(page).getByRole('button', { name: /Tour of the workshop/ });
      await expect(row).toBeVisible();
      await expect(text(page)).toBeHidden();
      await fits(page);
      await row.tap();
      await expect(text(page)).toHaveValue(api.get('tour').body);
      await fillsPage(page, 'note-bar');
      await expect(list(page)).toBeHidden();
      await fits(page);
      await button(page, 'Back to the list').tap();
      await expect(row).toBeVisible();
      await expect(text(page)).toBeHidden();
      await fits(page);
      const back = await androidBack(page);
      expect(await back.press()).toBe(true);
      await row.tap();
      await expect(text(page)).toBeVisible();
      expect(await back.press()).toBe(false);
      await expect(row).toBeVisible();
    });
  });
}

test('offline writing creates a local note, then the next exchange updates the list', async ({ page }) => {
  const api = new NotesApi([stored({ id: 'old', body: 'Before the trip' })]);
  api.model = false;
  const { sent, pair } = await open(page, api);
  await expect(text(page)).toHaveValue('Before the trip');
  await expect(button(page, 'Summarize')).toHaveCount(0);
  await expect(button(page, 'Tidy up')).toHaveCount(0);
  await button(page, 'New note').tap();
  await text(page).fill('On the train');
  await saved(page);
  expect(sent('create')).toEqual([{ id: expect.stringMatching(/^[0-9a-f]{32}$/), title: '', body: 'On the train' }]);
  const id = String(sent('create')[0].id);
  expect(api.get(id).body).toBe('On the train');
  await list(page).getByRole('button', { name: /Before the trip/ }).tap();
  await expect(text(page)).toHaveValue('Before the trip');
  await expect(list(page)).toContainText('On the train');
  api.change(id, { body: 'From the laptop' });
  pair.last++;
  await page.clock.runFor(2500);
  await expect(list(page)).toContainText('From the laptop');
});

test('the clash retry keeps the other device’s text and See it opens that version', async ({ page }) => {
  const { api, sent } = await open(page);
  await expect(text(page)).toHaveValue(api.get('tour').body);
  api.change('tour', { body: 'Written on the laptop' });
  await text(page).fill('Written here');
  await saved(page);
  await expect(page.getByText('This note was also changed in another window or on another device.')).toBeVisible();
  expect(sent('save')).toEqual([{ id: 'tour', revision: 4, body: 'Written here' },
    { id: 'tour', revision: 5, body: 'Written here', keep: true }]);
  await button(page, 'See it').tap();
  await expect(page.getByTestId('note-version')).toHaveText('Written on the laptop');
});

const footer = (page: Page) => page.getByRole('group', { name: 'This note' });

test('Android dictation goes on through phrases and pauses until Stop, and the note stays usable', async ({ page }) => {
  const { api } = await open(page, new NotesApi([stored({ id: 'errands', body: 'Today please' })]));
  await expect(text(page)).toHaveValue('Today please');
  await text(page).evaluate((area: HTMLTextAreaElement) => area.setSelectionRange(5, 5));
  const host = dictation(page);
  await button(page, 'Start dictation').tap();
  await expect(footer(page)).toContainText('Starting…');
  await host.listening();
  await expect(footer(page)).toContainText('Listening…');
  await host.say('buy oil');
  await expect(text(page)).toHaveValue('Today buy oil please');
  await host.say('and nails');
  await expect(text(page)).toHaveValue('Today buy oil and nails please');
  await saved(page);
  expect(api.get('errands').body).toBe('Today buy oil and nails please');
  // The page is not held: words typed meanwhile stay, and the next phrase goes where the cursor is then.
  await text(page).press('End');
  await text(page).pressSequentially('. Later');
  await page.clock.runFor(5 * 60_000);
  await expect(footer(page)).toContainText('Listening…');
  await host.say('call Dan');
  await expect(text(page)).toHaveValue('Today buy oil and nails please. Later call Dan');
  expect(host.started).toHaveLength(1);
  expect(host.stopped).toEqual([]);
  await expect(button(page, 'Stop dictation')).toBeEnabled();
  await fits(page);
  await button(page, 'Stop dictation').tap();
  expect(host.stopped).toEqual(host.started);
  // The words said just before Stop still come.
  await expect(footer(page)).toContainText('Writing the last words…');
  await expect(button(page, 'Stop dictation')).toBeDisabled();
  await host.say('tonight');
  await host.end();
  await expect(button(page, 'Start dictation')).toBeEnabled();
  await expect(footer(page).getByRole('alert')).toHaveCount(0);
  await expect(text(page)).toHaveValue('Today buy oil and nails please. Later call Dan tonight');
  await saved(page);
  expect(api.get('errands').body).toBe('Today buy oil and nails please. Later call Dan tonight');
});

test('Android dictation goes on at the end of a note nobody tapped, and at a cursor placed at its very start', async ({ page }) => {
  const long = Array.from({ length: 80 }, (_, i) => `Line ${i + 1}`).join('\n');
  await open(page, new NotesApi([stored({ id: 'errands', body: long })]));
  await expect(text(page)).toHaveValue(long);
  const host = dictation(page);
  await button(page, 'Start dictation').tap();
  await host.listening();
  await host.say('buy oil');
  await expect(text(page)).toHaveValue(`${long} buy oil`);
  // The words are in view, and no keyboard came up for them.
  const area = (await text(page).boundingBox())!, bar = (await footer(page).boundingBox())!;
  expect(area.y + area.height).toBeLessThanOrEqual(bar.y);
  await expect(text(page)).not.toBeFocused();
  await button(page, 'Stop dictation').tap();
  await host.end();
  await text(page).evaluate(area => area.scrollIntoView({ block: 'start' }));
  await text(page).tap({ position: { x: 1, y: 8 } });
  expect(await text(page).evaluate((area: HTMLTextAreaElement) => area.selectionEnd)).toBe(0);
  await button(page, 'Start dictation').tap();
  await host.listening();
  await host.say('Today');
  await expect(text(page)).toHaveValue(`Today ${long} buy oil`);
});

test('Android dictation says why it ended, and what it needs', async ({ page }) => {
  await open(page, new NotesApi([stored({ id: 'errands', body: 'Today' })]));
  const host = dictation(page);
  const alert = footer(page).getByRole('alert');
  await button(page, 'Start dictation').tap();
  await host.listening();
  await host.end('Speech recognition needs the network on this phone.');
  await expect(alert).toHaveText('Speech recognition needs the network on this phone.');
  await host.say('too late');
  await button(page, 'Start dictation').tap();
  await expect(alert).toHaveCount(0);
  // A phrase for a dictation that ended is not this one's.
  await host.say('too late', host.started[0]);
  await host.end('Stop the recording before dictating.');
  await expect(alert).toHaveText('Stop the recording before dictating.');
  await expect(text(page)).toHaveValue('Today');
  expect(host.stopped).toEqual([]);
  page.removeAllListeners('dialog');
  page.on('dialog', dialog => dialog.dismiss());
  await button(page, 'Start dictation').tap();
  await expect(alert).toHaveText('Dictation needs Istaryo Ranyar, the Android app.');
});

test('leaving a note or Notes stops Android dictation, whose words never reach another note', async ({ page }) => {
  const { api } = await open(page);
  const host = dictation(page);
  await button(page, 'Start dictation').tap();
  await host.listening();
  await list(page).getByRole('button', { name: /Van service/ }).tap();
  await expect(text(page)).toHaveValue(api.get('service').body);
  expect(host.stopped).toEqual(host.started);
  await host.say('for the workshop', host.started[0]);
  await expect(text(page)).toHaveValue(api.get('service').body);
  await button(page, 'Start dictation').tap();
  await host.listening();
  await page.getByRole('complementary').getByRole('button', { name: /^Board/ }).tap();
  await expect(text(page)).toHaveCount(0);
  expect(host.started).toHaveLength(2);
  expect(host.stopped).toEqual(host.started);
});

test('the hook Ranyar calls as it leaves the screen saves words typed just before it, and ends only then', async ({ page }) => {
  const { api, sent } = await open(page);
  await text(page).fill('Ask about the spare belts');
  let answer = () => {};
  api.hold = { path: /./, until: new Promise<void>(resolve => { answer = resolve; }) };
  expect(sent('save')).toEqual([]);
  const ended = page.evaluate(() => window.ranyarSaveNotes!().then(() => 'ended'));
  await expect.poll(() => sent('save')).toEqual([{ id: 'tour', revision: 4, body: 'Ask about the spare belts', done: true }]);
  expect(await Promise.race([ended, page.evaluate(() => 'waiting')])).toBe('waiting');
  expect(api.get('tour').body).not.toBe('Ask about the spare belts');
  answer();
  expect(await ended).toBe('ended');
  expect(api.get('tour').body).toBe('Ask about the spare belts');
  // Nothing more to save: it ends without another request, also on another page.
  await button(page, 'Home').tap();
  await page.evaluate(() => window.ranyarSaveNotes!());
  expect(sent('save')).toHaveLength(1);
});

test('the hook ends when the phone cannot save the words, and they stay on the page', async ({ page }) => {
  const { api } = await open(page);
  await text(page).fill('Ask about the spare belts');
  api.fail = { method: 'PATCH', path: /tour/, with: 500, error: 'The disk is full.' };
  await page.evaluate(() => window.ranyarSaveNotes!());
  await expect(text(page)).toHaveValue('Ask about the spare belts');
  await expect(page.getByRole('group', { name: 'This note' }).getByRole('alert')).toContainText('The disk is full.');
});
