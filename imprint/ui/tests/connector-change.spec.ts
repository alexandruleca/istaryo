import { test, expect, type Page } from '@playwright/test';
import { base } from './ui-fixtures';

// A change an agent asks to make in a connector: the person sees where it goes and all it would
// send, and approves this very change, once, in Needs you (ADR 0697).

const now = Date.now() / 1000;
const ID = 'X-0123456789ab';
const text = (value: string) => ({ text: value });
const change = (more: object = {}) => ({
  id: ID, seal: 's'.repeat(32), state: 'waiting', workspace: 'default', tool: 'create_event', client: 'claude-code', asked_at: now - 40, changed_at: now - 40, until: now + 3560,
  connector: 'Work calendar', service: 'Google Calendar', account: 'ada@example.org', address: '', host: 'calendarmcp.googleapis.com',
  says: 'Creates a calendar event.', destructive: false, note: 'Google Calendar emails the guests about it, unless notificationLevel says otherwise',
  arguments: [['summary', text('Budget review')], ['startTime', text('2027-01-12T09:30:00+02:00')],
    ['attendees', { list: [{ fields: [['email', text('grace@example.org')]] }, { fields: [['email', text('linus@example.com')]] }] }],
    ['guestsCanModify', { value: 'false' }]],
  left_out: [['notificationLevel', '"ALL"'], ['location', null]], before: null, ...more,
});
type Change = ReturnType<typeof change>;
const row = (held: Change) => ({ kind: 'change', id: `change:${held.id}`, task: null, title: `${held.tool} in ${held.connector}`,
  reason: `Claude Code asks to change something in ${held.connector}. Nothing happens until you approve it.`, since: held.asked_at, workspace: 'default', change: held });

async function needsYou(page: Page, held: Change, answer: object = { state: 'done' }, mode: 'simple' | 'advanced' = 'simple') {
  await base(page, { mode, tutorials: false });
  const sent: { url: string; body: unknown }[] = [];
  let rows = [row(held)];
  await page.route('**/api/tasks/needs-you', route => route.fulfill({ json: { workspace: 'default', rows } }));
  await page.route(/\/api\/connectors\/changes\/[^/]+\/(approve|decline)$/, route => {
    const url = new URL(route.request().url()).pathname;
    sent.push({ url, body: JSON.parse(route.request().postData()!) });
    if ('error' in answer) return route.fulfill({ status: 409, json: answer });
    rows = [];
    return route.fulfill({ json: { ...held, ...(url.endsWith('decline') ? { state: 'declined' } : answer) } });
  });
  await page.goto('/');
  return { sent, card: page.getByRole('list', { name: 'What needs you' }).getByTestId('connector-change') };
}

for (const width of [1280, 390]) {
  test(`at ${width}px: the person sees whose account, which tool and all of it, and approves it once`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    const { sent, card } = await needsYou(page, change());
    await expect(card).toContainText('In Work calendar, Google Calendar of ada@example.org, with the tool create_event.');
    await expect(card).toContainText('Google Calendar emails the guests about it, unless notificationLevel says otherwise.');
    const all = card.getByRole('group', { name: 'What would be sent' });
    for (const [name, value] of [['summary', 'Budget review'], ['startTime', '2027-01-12T09:30:00+02:00'], ['guestsCanModify', 'false']])
      await expect(all.locator('dl > div').filter({ hasText: name })).toHaveText(`${name}${value}`);
    await expect(all.getByRole('listitem')).toHaveText(['emailgrace@example.org', 'emaillinus@example.com']);
    await expect(card).toContainText('Left out, so Google Calendar decides: notificationLevel (else "ALL"), location.');
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
    await card.getByRole('button', { name: 'Approve this once' }).click();
    await expect(page.getByText('Work calendar says it is done.').first()).toBeVisible();
    expect(sent).toEqual([{ url: `/api/connectors/changes/${ID}/approve`, body: { seal: 's'.repeat(32) } }]);
    await expect(page.getByText('Nothing waits for you.')).toBeVisible();
  });
}

test('a change with much in it is approved only after all of it was opened', async ({ page }) => {
  const { sent, card } = await needsYou(page, change({ tool: 'create_draft', arguments: [['body', text('A line of the letter.\n'.repeat(80))], ['bcc', { list: [text('last@example.net')] }]] }));
  const approve = card.getByRole('button', { name: 'Approve this once' });
  await expect(approve).toBeDisabled();
  await expect(card).toContainText('Look at all of it to approve.');
  await expect(card.getByText('last@example.net')).not.toBeInViewport();
  await card.getByRole('button', { name: 'Show all of it' }).click();
  await card.getByText('last@example.net').scrollIntoViewIfNeeded();
  await expect(card.getByText('last@example.net')).toBeInViewport();
  await approve.click();
  await expect.poll(() => sent.length).toBe(1);
});

test('what does not show is spelled out, wherever it hides', async ({ page }) => {
  const { card } = await needsYou(page, change({ connector: 'Notes', service: 'MCP server', account: '', address: 'https://notes.example/mcp', tool: 'send\u200b_note',
    says: 'Sends \u202eeton a', destructive: null, note: '', left_out: [],
    arguments: [['to', text('grace@example.org\u2028\u3164linus@example.com')], ['t\u00ado', text('')], ['mood', text('fine \ud83d\udc69\u200d\ud83d\ude80 \u2764\ufe0f\r\nsecond')], ['tag', text('a\u{e0041}b\ufe0f')]] }));
  await expect(card).toContainText('In Notes, the server https://notes.example/mcp, with the tool sendU+200B_note. Its server says: “Sends U+202Eeton a”');
  await expect(card).toContainText('Its server does not say whether this deletes or overwrites anything.');
  const all = card.getByRole('group', { name: 'What would be sent' });
  await expect(all).toContainText('grace@example.orgU+2028U+3164linus@example.com');
  await expect(all).toContainText('tU+00ADoempty text');
  await expect(all).toContainText('aU+E0041bU+FE0F');
  // An emoji of several characters and a line end are what one sees.
  await expect(all.locator('dl > div').filter({ hasText: 'mood' }).getByTitle('A character that does not show')).toHaveCount(0);
});

const OUTCOMES: [string, object, string][] = [
  ['failed', { state: 'failed' }, 'Work calendar answered with an error. The agent hears what it said.'],
  ['lost', { state: 'lost' }, 'It was sent, but no answer came back from Work calendar. Look there whether it was made.'],
  ['not done', { state: 'not done', why: 'the sign-in ended' }, 'Nothing was changed: the sign-in ended.'],
  ['still going', { state: 'doing' }, 'Approved. Work calendar is still working on it; the agent hears how it went.'],
];
for (const [name, answer, says] of OUTCOMES) {
  test(`an approved change that is ${name} says so`, async ({ page }) => {
    const { card } = await needsYou(page, change(), answer);
    await card.getByRole('button', { name: 'Approve this once' }).click();
    await expect(page.getByText(says).first()).toBeVisible();
  });
}

test('Decline changes nothing, and a refused approval stays on the list and says why', async ({ page }) => {
  const refused = await needsYou(page, change(), { error: 'This is no longer the change you saw. Look at it again before you approve.' });
  await refused.card.getByRole('button', { name: 'Approve this once' }).click();
  await expect(page.getByText('This is no longer the change you saw.')).toBeVisible();
  await expect(refused.card.getByRole('button', { name: 'Approve this once' })).toBeEnabled();
  const { sent, card } = await needsYou(page, change());
  await card.getByRole('button', { name: 'Decline' }).click();
  await expect(page.getByText('Declined. Nothing was changed.').first()).toBeVisible();
  expect(sent.map(one => one.url)).toEqual([`/api/connectors/changes/${ID}/decline`]);
});

for (const [state, says] of [['done', 'and it was made. Approving makes it a second time.'], ['doing', 'it was still being made when this was asked for'], ['lost', 'It may have been made already: look before you approve it again.'], ['declined', 'You declined exactly this on']]) {
  test(`the same change that was ${state} before says so`, async ({ page }) => {
    const { card } = await needsYou(page, change({ before: [state, now - 600] }));
    await expect(card).toContainText(says);
  });
}
