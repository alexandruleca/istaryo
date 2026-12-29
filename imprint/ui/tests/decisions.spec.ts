import { test, expect, type Page } from '@playwright/test';
import { allow, DAY, entry, HOUR, mockDecisions, NOON, question, SOME } from './decisions-fixtures';
import { base } from './ui-fixtures';

// The Decisions page (ADR 0705): what the person decided, day by day, why, and what was learned from it.

const row = (page: Page, id: string) => page.locator(`[data-decision="${id}"]`);
const open = async (page: Page, address = '/decisions/') => {
  await page.goto(address);
  await expect(page.getByRole('heading', { name: 'Decisions', level: 1 })).toBeVisible();
};

for (const [mode, width] of [['advanced', 1280], ['simple', 390]] as const) {
  test(`${mode} at ${width}px: each day's decisions read as sentences with the reason and what was learned`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await mockDecisions(page, SOME, { mode });
    await open(page);
    await expect(page.getByRole('navigation', { name: 'Imprint pages' }).getByRole('link', { name: 'Decisions' })).toHaveAttribute('aria-current', 'page');
    const today = page.getByRole('region', { name: /^Today, / });
    await expect(today.getByRole('listitem')).toHaveCount(3);
    await expect(row(page, 'd-deny')).toContainText('Denied npm install left-pad');
    await expect(row(page, 'd-deny')).toContainText('“Write a small helper before adding a dependency.”');
    await expect(row(page, 'd-deny').getByRole('link', { name: /^Guideline: Write a small helper/ })).toHaveAttribute('href', /\/core\/#guidelines$/);
    await expect(row(page, 'd-ask')).toContainText('Chose In the database instead of the recommended In memory');
    await expect(row(page, 'd-ask')).toContainText('Claude Code asked: Where should the cart keep its totals?');
    await expect(row(page, 'd-ask').getByRole('link')).toHaveText(mode === 'simple' ? 'Recorded in About you' : 'Recorded in Core memories');
    const yesterday = page.getByRole('region', { name: /^Yesterday, / });
    await expect(yesterday).toContainText('Chose Keep the old format instead of the recommended Migrate on read');
    await expect(yesterday).toContainText('“Customers read the old files.” added');
    await expect(yesterday).toContainText('Answered “Green, it is our brand”');
    await expect(row(page, 'd-mend')).toContainText('Changed what Mend had decided on Name the export');
    await expect(row(page, 'd-mend')).toContainText('Wanted instead: “Name it after the customer”');
    await expect(row(page, 'd-long')).toContainText('Always allowed Check every file');
    await expect(page.getByText('Kept on this device; what is learned from them reaches your paired devices. Nothing here allows an agent anything')).toBeVisible();
    // Nothing is wider than the window.
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  });
}

test('a day\'s routine allows are one line that opens', async ({ page }) => {
  await mockDecisions(page);
  await open(page);
  const fold = page.getByRole('button', { name: /^3 routine allows/ });
  await expect(fold).toContainText('npm test · git status · ls src');
  await expect(row(page, 'd-r1')).toHaveCount(0);
  await fold.press('Enter');
  await expect(fold).toHaveAttribute('aria-expanded', 'true');
  await expect(page.getByRole('list', { name: 'Routine allows' }).getByRole('listitem')).toHaveCount(3);
  // A search is for one decision, so nothing is folded away then.
  await page.getByRole('textbox', { name: 'Find a decision' }).fill('git status');
  await expect(page.getByRole('button', { name: /routine allow/ })).toHaveCount(0);
  await expect(row(page, 'd-r2')).toContainText('Allowed git status');
});

test('a decision opens to all that was asked, with every option', async ({ page }) => {
  await mockDecisions(page, [...SOME, entry('d-two', NOON - 9 * DAY, { source: 'question', outcome: 'answer', questions: [
    question('First?', ['One', 'Two'], { chose: [1] }), question('Second?', ['Three', 'Four'], { chose: [0], said: 'but later' })] })]);
  await open(page);
  const ask = row(page, 'd-ask');
  await ask.getByRole('button', { name: /^Chose In the database/ }).click();
  const options = ask.getByRole('list', { name: 'Its options' }).getByRole('listitem');
  await expect(options).toHaveText([/In memory\s*Recommended/, /In the database\s*You chose this/, /In a file/]);
  await expect(ask).toContainText('answered in Istaryo');
  const long = row(page, 'd-long');
  await expect(long).not.toContainText('json.tool');
  await long.getByRole('button', { name: /^Always allowed/ }).click();
  await expect(long).toContainText('python -m json.tool');
  await expect(row(page, 'd-two')).toContainText('Chose Two instead of the recommended One');
  await expect(row(page, 'd-two')).toContainText('Chose Three, and said “but later”');
  const board = row(page, 'd-board');
  await board.getByRole('button', { name: /^Chose Keep/ }).click();
  await board.getByRole('button', { name: 'T-abc12' }).click();
  await expect(page).toHaveURL(/\/agents\/\?task=T-abc12/);
});

test('a reason is added with the keyboard, changed, and taken away', async ({ page }) => {
  const state = await mockDecisions(page);
  await open(page);
  const ask = row(page, 'd-ask');
  await ask.getByRole('button', { name: 'Add why' }).press('Enter');
  const field = page.getByRole('textbox', { name: 'Why you decided this' });
  await expect(field).toBeFocused();
  await field.fill('Two tabs must agree, hunter2');
  await field.press('Enter');
  await expect(ask).toContainText('“Two tabs must agree, [REDACTED]”');  // as it is kept
  await expect(ask.getByRole('button', { name: 'Change why' })).toBeFocused();
  await expect(page.getByRole('button', { name: /^With why 4$/ })).toBeVisible();
  await ask.getByRole('button', { name: 'Change why' }).click();
  await field.fill('Never mind');
  await field.press('Escape');
  await expect(ask).toContainText('“Two tabs must agree, [REDACTED]”');
  await ask.getByRole('button', { name: 'Change why' }).click();
  await field.fill('');
  await expect(ask).toContainText('What was learned from it stays.');
  await ask.getByRole('button', { name: 'Take it away' }).click();
  await expect(ask.getByRole('button', { name: 'Add why' })).toBeFocused();
  expect(state.explained).toEqual([['d-ask', { why: 'Two tabs must agree, hunter2' }], ['d-ask', { why: '' }]]);
});

test('a reason that could not be kept stays in its field', async ({ page }) => {
  await mockDecisions(page);
  await page.route('**/api/agents/decisions/d-ask/why', route => route.fulfill({ status: 404, json: { error: 'That decision is no longer kept' } }));
  await open(page);
  await row(page, 'd-ask').getByRole('button', { name: 'Add why' }).click();
  const field = page.getByRole('textbox', { name: 'Why you decided this' });
  await field.fill('Two tabs must agree');
  await field.press('Enter');
  await expect(page.getByText('That decision is no longer kept')).toBeVisible();
  await expect(field).toHaveValue('Two tabs must agree');
});

test('deleting asks first, says what stays, and moves on to the next decision', async ({ page }) => {
  const state = await mockDecisions(page);
  await open(page);
  await row(page, 'd-ask').getByRole('button', { name: 'Delete this decision' }).click();
  const dialog = page.getByRole('alertdialog', { name: 'Delete this decision?' });
  await expect(dialog).toContainText('are deleted from this device. What was learned from it stays in Core memories, where you can retire it.');
  await dialog.getByRole('button', { name: 'Keep it' }).click();
  await expect(dialog).toHaveCount(0);
  expect(state.deleted).toEqual([]);
  await row(page, 'd-board').getByRole('button', { name: 'Delete this decision' }).click();
  await expect(dialog).toContainText('nothing more is learned from it on this device. The task keeps your answer in its history.');
  await dialog.getByRole('button', { name: 'Delete' }).click();
  await expect(row(page, 'd-board')).toHaveCount(0);
  await expect(row(page, 'd-words').getByRole('button', { name: /^Answered/ })).toBeFocused();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Decisions8');
  expect(state.deleted).toEqual(['d-board']);
});

test('the list is narrowed by kind, project and words, and says when nothing matches', async ({ page }) => {
  const state = await mockDecisions(page);
  await open(page);
  await page.getByRole('button', { name: /^Not as recommended/ }).click();
  await expect(page.locator('[data-decision]')).toHaveCount(3);
  await page.getByRole('combobox', { name: 'Project' }).click();
  await page.getByRole('option', { name: 'site' }).click();
  await expect(page.locator('[data-decision]')).toHaveCount(1);
  await page.getByRole('textbox', { name: 'Find a decision' }).fill('nothing like it');
  await expect(page.getByText('No decision matches.')).toBeVisible();
  expect(new URLSearchParams(state.requests.at(-1)).get('q')).toBe('nothing like it');
  await page.getByRole('button', { name: 'Clear the filters' }).click();
  await expect(row(page, 'd-deny')).toBeVisible();
});

test('older decisions are read below the ones shown, and keep what is changed there', async ({ page }) => {
  const many = Array.from({ length: 7 }, (_, i) => entry(`d-${i}`, NOON - i * HOUR, { outcome: 'deny', command: `rm ${i}` }));
  const state = await mockDecisions(page, many, { lines: 3 });
  await open(page);
  await expect(page.locator('[data-decision]')).toHaveCount(3);
  await page.getByRole('button', { name: 'Show older' }).click();
  await expect(page.locator('[data-decision]')).toHaveCount(6);
  await row(page, 'd-4').getByRole('button', { name: 'Add why' }).click();
  await page.getByRole('textbox', { name: 'Why you decided this' }).fill('Too broad');
  await page.keyboard.press('Enter');
  await expect(row(page, 'd-4')).toContainText('“Too broad”');
  // One that came meanwhile does not push another out of both parts.
  state.entries.unshift(entry('d-new', NOON + 60, { command: 'ls' }));
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await page.getByRole('button', { name: 'Show older' }).click();
  await expect(row(page, 'd-6')).toBeVisible();
  expect(await page.locator('[data-decision]').evaluateAll(rows => rows.map(r => r.getAttribute('data-decision')))).toEqual(many.map(e => e.id));
  await expect(page.getByRole('button', { name: 'Show older' })).toHaveCount(0);
});

test('an address can ask for the reason of a folded decision', async ({ page }) => {
  const state = await mockDecisions(page);
  await open(page, '/decisions/?why=d-r2');
  const field = row(page, 'd-r2').getByRole('textbox', { name: 'Why you decided this' });
  await expect(field).toBeFocused();
  await field.fill('It only reads');
  await field.press('Enter');
  await expect(row(page, 'd-r2')).toContainText('“It only reads”');
  await expect(page.getByRole('button', { name: /^2 routine allows/ })).toBeVisible();
  await expect(page).toHaveURL(/\/decisions\/(#.*)?$/);
  expect(state.explained).toEqual([['d-r2', { why: 'It only reads' }]]);
});

test('no decision, a failed read and a page that can only read are each said', async ({ page, context }) => {
  await mockDecisions(page, []);
  await open(page);
  await expect(page.getByText('No decisions yet')).toBeVisible();
  await expect(page.getByRole('toolbar', { name: 'Filters' })).toHaveCount(0);

  const failing = await context.newPage();
  await mockDecisions(failing);
  let broken = true;
  await failing.route(/\/api\/agents\/decisions(\?|$)/, route => (broken ? route.fulfill({ status: 500, json: { error: 'database is locked' } }) : route.fallback()));
  await failing.goto('/decisions/');
  const problem = failing.getByRole('main').getByRole('alert');
  await expect(problem).toContainText('Could not load your decisions: database is locked');
  broken = false;
  await failing.getByRole('button', { name: 'Try again' }).click();
  await expect(row(failing, 'd-deny')).toBeVisible();
  await expect(problem).toHaveCount(0);

  const reading = await context.newPage();
  await base(reading);
  let asked = 0;
  await reading.route(/\/api\/agents\/decisions/, route => { asked += 1; return route.fulfill({ status: 403, json: {} }); });
  await reading.goto('/decisions/');
  await expect(reading.getByRole('heading', { name: 'Your decisions open in your own dashboard' })).toBeVisible();
  expect(asked).toBe(0);
});

test('while it reads, the page says so', async ({ page }) => {
  await mockDecisions(page, [allow('d-1', NOON, 'ls')]);
  let answer = () => {};
  const held = new Promise<void>(resolve => { answer = resolve; });
  await page.route(/\/api\/agents\/decisions(\?|$)/, async route => { await held; await route.fallback(); });
  await open(page);
  await expect(page.getByRole('status', { name: 'Loading your decisions' })).toBeVisible();
  answer();
  await expect(page.getByRole('button', { name: /^1 routine allow\b/ })).toBeVisible();
});
