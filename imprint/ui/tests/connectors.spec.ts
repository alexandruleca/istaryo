import { test, expect, type Page } from '@playwright/test';
import { base } from './ui-fixtures';

// Connectors (imprint/connectors): services the person signs in to in their
// browser, which agents then read through Istaryo.

type Row = Record<string, unknown> & { id: string; name: string; wider: string[] };
const row = (rest: Partial<Row>): Row => ({
  id: 'gmail', name: 'Gmail', kind: 'gmail', url: 'https://gmailmcp.googleapis.com/mcp/v1self', reads: 'Search and read your mail', scopes: ['mail.readonly'],
  shared: false, google_client: '', offered: [], granted: [], open: false, ready: false, kept_in: '', signed_in_at: null, problem: '', waiting: false, error: '',
  writes: false, changes: 'Write drafts, change labels, and move mail to spam or the trash. No mail is sent: you send a draft yourself, in Gmail', adds: ['mail.modify'], wider: [], account: '', asks_changes: false, ...rest,
});
const SERVICES = [
  { id: 'gmail', title: 'Gmail', reads: 'Search and read your mail' },
  { id: 'google-calendar', title: 'Google Calendar', reads: 'Read your calendars' },
  { id: 'server', title: 'MCP server', reads: 'What the server marks as reading' },
];

/** The routes of connectors_api.py. `finish` is the browser coming back from the sign-in page. */
async function connectors(page: Page, { rows = [] as Row[], workspaces = 1, elsewhere = [] as { name: string; workspace: string; google_client: string }[], confirmed = true,
  paired = [] as Record<string, unknown>[], lent_to = [] as string[] } = {}) {
  const requests: { method: string; path: string; body: Record<string, unknown> | null }[] = [];
  const change = (id: string, rest: Partial<Row>) => { rows = rows.map(found => (found.id === id ? { ...found, ...rest } : found)); };
  await page.context().route('https://id.example/**', route => route.fulfill({ contentType: 'text/html', body: '<h1>Allow Istaryo?</h1>' }));
  await page.route('**/api/connectors**', async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace('/api/connectors', '');
    const body = request.postData() ? request.postDataJSON() : null;
    const method = request.method();
    if (method !== 'GET') requests.push({ method, path, body });
    const id = path.split('/')[1];
    let more: Record<string, unknown> = {};
    if (path.endsWith('/shared')) change(id, { shared: body.shared });
    if (path.endsWith('/changes')) {
      const signs = body.on && !rows.find(found => found.id === id)?.wider.length;
      change(id, signs ? { waiting: true, error: '', asks_changes: true } : { writes: body.on });
      more = { url: signs ? 'https://id.example/authorize?state=x' : '' };
    }
    if (id === 'google') rows = rows.map(found => (found.google_client === decodeURIComponent(path.split('/')[2]) ? { ...found, google_client: body.client_id, ready: false } : found));
    if (method === 'POST' && !path) {
      if (body.url === 'http://notes.example/mcp') return route.fulfill({ status: 400, json: { error: 'The address must start with https://' } });
      const added = body.kind === 'server' ? row({ id: 'notes', name: body.name, kind: 'server', url: body.url, scopes: ['notes:read'], offered: ['notes:read', 'notes:write'] })
        : row({ id: body.name.toLowerCase().replaceAll(' ', '-'), kind: body.kind, name: body.name, google_client: body.google.client_id });
      rows = [...rows, added];
      more = { id: added.id };
    }
    if (path.endsWith('/sign-in')) {
      change(id, { waiting: method === 'POST', error: '' });
      if (method === 'POST') return route.fulfill({ json: { url: 'https://id.example/authorize?state=x' } });
    }
    if (path.endsWith('/sign-out')) { change(id, { ready: false }); more = { confirmed }; }
    if (method === 'DELETE' && !path.endsWith('/sign-in')) { rows = rows.filter(found => found.id !== id); more = { confirmed }; }
    const everything = [...rows, ...elsewhere];
    const clients = [...new Set(everything.map(found => found.google_client).filter(Boolean))];
    await route.fulfill({ json: {
      workspace: 'default', workspaces, connectors: rows, paired, lent_to, elsewhere: elsewhere.map(({ name, workspace }) => ({ name, workspace })), services: SERVICES,
      google_clients: clients.map(client => ({ id: client, used_by: everything.filter(found => found.google_client === client).map(found => found.name) })), ...more,
    } });
  });
  return { requests, finish: (id: string, rest: Partial<Row>) => change(id, { waiting: false, ...rest }) };
}

const CLIENT = '123.apps.googleusercontent.com';
const OTHER = '456.apps.googleusercontent.com';

test('Gmail is set up with the person’s own Google client, signed in to in the browser and connected', async ({ page }) => {
  await base(page, { mode: 'simple', tutorials: false });
  const { requests, finish } = await connectors(page);
  await page.goto('/connectors/');
  await expect(page.getByText('No connectors yet')).toBeVisible();
  await page.getByRole('button', { name: 'Add a connector' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByRole('link', { name: /Google's setup for personal use/ })).toHaveAttribute('href', /^https:\/\/console\.cloud\.google\.com\/auth\/overview\/personal\?.*clientType=desktop&isAgent=true$/);
  await expect(dialog.getByRole('combobox', { name: 'Google account' })).toHaveCount(0);
  await dialog.getByLabel('Client ID').fill(CLIENT);
  await dialog.getByLabel('Client secret').fill('GOCSPX-typed');
  await dialog.getByRole('button', { name: 'Continue' }).click();
  await expect(dialog.getByRole('heading', { name: 'Sign in to Gmail' })).toBeVisible();
  const opened = page.waitForEvent('popup');
  await dialog.getByRole('button', { name: 'Open the sign-in page' }).click();
  await expect((await opened).getByRole('heading', { name: 'Allow Istaryo?' })).toBeVisible();
  await expect(dialog.getByRole('status')).toContainText('Waiting for you to sign in');
  await expect(dialog.getByRole('link', { name: 'Open it here' })).toHaveAttribute('href', 'https://id.example/authorize?state=x');
  finish('gmail', { ready: true });
  await expect(dialog).toBeHidden();
  await expect(page.getByRole('list', { name: 'Connectors' }).getByRole('listitem')).toContainText(['Connected']);
  expect(requests).toEqual([
    { method: 'POST', path: '', body: { kind: 'gmail', name: 'Gmail', workspace: 'default', google: { client_id: CLIENT, client_secret: 'GOCSPX-typed' } } },
    { method: 'POST', path: '/gmail/sign-in', body: {} },
  ]);
  await expect(page.locator('body')).not.toContainText('GOCSPX-typed');
  // With one workspace there is nothing to share it with.
  await expect(page.getByRole('switch', { name: /^Share/ })).toHaveCount(0);
});

test('a second Google account gets its own client, and a calendar takes the one its account has', async ({ page }) => {
  await base(page, { mode: 'simple', tutorials: false });
  const { requests } = await connectors(page, { rows: [row({ ready: true, google_client: CLIENT })] });
  await page.goto('/connectors/');
  const dialog = page.getByRole('dialog');
  await page.getByRole('button', { name: 'Add a connector' }).click();
  await expect(dialog.getByLabel('Name')).toHaveValue('Gmail 2');
  const account = dialog.getByRole('combobox', { name: 'Google account' });
  await expect(account).toHaveText('Another Google account');
  await dialog.getByLabel('Name').fill('Work mail');
  await dialog.getByLabel('Client ID').fill(OTHER);
  await dialog.getByLabel('Client secret').fill('GOCSPX-typed');
  await dialog.getByRole('button', { name: 'Continue' }).click();
  await expect(dialog.getByRole('heading', { name: 'Sign in to Work mail' })).toBeVisible();
  await dialog.getByRole('button', { name: 'Later' }).click();

  await page.getByRole('button', { name: 'Add a connector' }).click();
  await dialog.getByRole('combobox', { name: 'Service' }).click();
  await page.getByRole('option', { name: 'Google Calendar' }).click();
  await expect(dialog.getByLabel('Name')).toHaveValue('Google Calendar');
  await expect(account).toHaveText('The account of Gmail');
  await expect(dialog.getByLabel('Client secret')).toHaveCount(0);
  await account.click();
  await page.getByRole('option', { name: 'The account of Work mail' }).click();
  await dialog.getByRole('button', { name: 'Continue' }).click();
  await expect(dialog.getByRole('heading', { name: 'Sign in to Google Calendar' })).toBeVisible();
  await dialog.getByRole('button', { name: 'Later' }).click();
  expect(requests.map(request => request.body)).toEqual([
    { kind: 'gmail', name: 'Work mail', workspace: 'default', google: { client_id: OTHER, client_secret: 'GOCSPX-typed' } },
    { kind: 'google-calendar', name: 'Google Calendar', workspace: 'default', google: { client_id: OTHER } },
  ]);

  await page.getByRole('button', { name: 'Change the Google client of Work mail and Google Calendar' }).click();
  await expect(dialog).toContainText('you sign in to Work mail and Google Calendar again');
  await expect(dialog.getByLabel('Client ID')).toHaveValue(OTHER);
  await dialog.getByLabel('Client secret').fill('GOCSPX-new');
  await dialog.getByRole('button', { name: 'Save' }).click();
  await expect(dialog).toBeHidden();
  expect(requests.at(-1)).toEqual({ method: 'PUT', path: `/google/${OTHER}`, body: { client_id: OTHER, client_secret: 'GOCSPX-new' } });
  // The client goes with the last connector that uses it, and only then.
  await page.getByRole('button', { name: 'Remove Work mail' }).click();
  await expect(page.getByRole('alertdialog')).not.toContainText('Its Google client is deleted');
  await page.getByRole('button', { name: 'Cancel' }).click();
  await page.getByRole('button', { name: 'Remove Gmail' }).click();
  await expect(page.getByRole('alertdialog')).toContainText('Its Google client is deleted from this computer too');
});

test('a connector is for one workspace, or shared with all of them', async ({ page }) => {
  await base(page, { mode: 'simple', tutorials: false });
  const { requests } = await connectors(page, { workspaces: 2, rows: [row({ ready: true, google_client: CLIENT })], elsewhere: [{ name: 'Gmail 2', workspace: 'work', google_client: OTHER }] });
  await page.goto('/connectors/');
  await expect(page.getByText('In other workspaces: Gmail 2 (work).')).toBeVisible();
  const shared = page.getByRole('switch', { name: 'Share Gmail with all workspaces' });
  await expect(shared).not.toBeChecked();
  await expect(page.getByRole('listitem').filter({ hasText: 'Gmail' })).toContainText('Only in the workspace default');
  await shared.click();
  await expect(shared).toBeChecked();
  await expect(page.getByRole('listitem').filter({ hasText: 'Gmail' })).toContainText('Shared with all workspaces');
  await page.getByRole('button', { name: 'Remove Gmail' }).click();
  await expect(page.getByRole('alertdialog')).toContainText('Agents of every workspace can no longer read it');
  await page.getByRole('button', { name: 'Cancel' }).click();
  await shared.click();
  await expect(shared).not.toBeChecked();
  expect(requests).toEqual([true, false].map(on => ({ method: 'PUT', path: '/gmail/shared', body: { shared: on, workspace: 'default' } })));
  // A name another workspace has is taken as well.
  await page.getByRole('button', { name: 'Add a connector' }).click();
  await expect(page.getByRole('dialog').getByLabel('Name')).toHaveValue('Gmail 3');
  // Another workspace's account can be chosen, and is never the suggestion.
  const account = page.getByRole('dialog').getByRole('combobox', { name: 'Google account' });
  await expect(account).toHaveText('Another Google account');
  await account.click();
  await expect(page.getByRole('option')).toHaveText(['The account of Gmail', 'The account of Gmail 2', 'Another Google account']);
});

test('a server is added by its address and asked only for the chosen permissions', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const { requests, finish } = await connectors(page);
  await page.goto('/connectors/');
  await page.getByRole('button', { name: 'Add a connector' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('combobox', { name: 'Service' }).click();
  await page.getByRole('option', { name: 'MCP server' }).click();
  await dialog.getByLabel('Name').fill('Notes');
  await dialog.getByLabel('Address').fill('http://notes.example/mcp');
  await dialog.getByRole('button', { name: 'Continue' }).click();
  await expect(dialog.getByRole('alert')).toHaveText('The address must start with https://');
  await dialog.getByLabel('Address').fill('https://notes.example/mcp');
  await dialog.getByRole('button', { name: 'Continue' }).click();
  await expect(dialog.getByRole('checkbox', { name: 'notes:read' })).toBeChecked();
  await expect(dialog.getByRole('checkbox', { name: 'notes:write' })).not.toBeChecked();
  const start = dialog.getByRole('button', { name: 'Open the sign-in page' });
  await dialog.getByRole('checkbox', { name: 'notes:read' }).click();
  await expect(start).toBeDisabled();
  await dialog.getByRole('checkbox', { name: 'notes:read' }).click();
  await start.click();
  await expect(dialog.getByRole('status')).toBeVisible();
  finish('notes', { error: 'Notes was not connected: the sign-in was declined' });
  await expect(dialog.getByRole('alert')).toHaveText('Notes was not connected: the sign-in was declined');
  await dialog.getByRole('button', { name: 'Try again' }).click();
  await expect(dialog.getByRole('status')).toBeVisible();
  finish('notes', { ready: true, granted: ['notes:read'] });
  await expect(dialog).toBeHidden();
  await expect(page.getByRole('listitem').filter({ hasText: 'https://notes.example/mcp' })).toContainText('Allowed: notes:read');
  expect(requests.filter(request => request.path === '/notes/sign-in').map(request => request.body)).toEqual([{ scopes: ['notes:read'] }, { scopes: ['notes:read'] }]);
});

test('leaving a sign-in stops waiting for it, and one that ended says so', async ({ page }) => {
  await base(page, { mode: 'simple', tutorials: false });
  const { requests } = await connectors(page, { rows: [row({ google_client: CLIENT, problem: 'The sign-in ended' })] });
  await page.goto('/connectors/');
  await expect(page.getByRole('listitem').filter({ hasText: 'Gmail' })).toContainText('The sign-in ended. Agents cannot read it until you sign in again.');
  await page.getByRole('button', { name: 'Sign in to Gmail' }).click();
  await page.getByRole('button', { name: 'Open the sign-in page' }).click();
  await page.getByRole('button', { name: 'Stop waiting' }).click();
  await expect(page.getByRole('dialog')).toBeHidden();
  await expect.poll(() => requests.at(-1)).toEqual({ method: 'DELETE', path: '/gmail/sign-in', body: null });
});

test('signing out and removing are confirmed, and say when the service did not', async ({ page }) => {
  await base(page, { mode: 'simple', tutorials: false });
  const { requests } = await connectors(page, { confirmed: false, rows: [row({ ready: true, google_client: CLIENT }), row({ id: 'google-calendar', name: 'Google Calendar', kind: 'google-calendar', ready: true, google_client: CLIENT })] });
  await page.goto('/connectors/');
  await page.getByRole('button', { name: 'Sign out of Gmail' }).click();
  const dialog = page.getByRole('alertdialog');
  await dialog.getByRole('button', { name: 'Cancel' }).click();
  expect(requests).toEqual([]);
  await page.getByRole('button', { name: 'Sign out of Gmail' }).click();
  await dialog.getByRole('button', { name: 'Sign out' }).click();
  await expect(page.getByText('Google may still list Istaryo until you also sign out of Google Calendar')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Sign in to Gmail' })).toBeVisible();
  await page.getByRole('button', { name: 'Remove Gmail' }).click();
  await dialog.getByRole('button', { name: 'Remove' }).click();
  await expect(page.getByRole('button', { name: 'Remove Gmail' })).toHaveCount(0);
  expect(requests.map(request => `${request.method} ${request.path}`)).toEqual(['POST /gmail/sign-out', 'DELETE /gmail']);
});

// Agents ask to change things only behind a switch of the person's own, off at first (ADR 0697).
const asks = (page: Page, name: string) => page.getByRole('switch', { name: `Let agents ask to change things in ${name}` });

test('agents may ask to change things only after a sign-in that allows it, and turning it off says what Google still allows', async ({ page }) => {
  await base(page, { mode: 'simple', tutorials: false });
  const { requests, finish } = await connectors(page, { rows: [row({ ready: true, google_client: CLIENT, account: 'ada@example.org' }), row({ id: 'google-calendar', name: 'Google Calendar', kind: 'google-calendar' })] });
  await page.goto('/connectors/');
  const mail = page.getByRole('list', { name: 'Connectors' }).getByRole('listitem').filter({ hasText: 'Gmail' });
  await expect(mail).toContainText('ada@example.org');
  await expect(mail).toContainText('Agents only read');
  // Nothing to switch before there is a sign-in.
  await expect(asks(page, 'Google Calendar')).toHaveCount(0);
  await expect(asks(page, 'Gmail')).not.toBeChecked();

  await asks(page, 'Gmail').click();
  const dialog = page.getByRole('dialog', { name: 'Let agents ask to change things in Gmail?' });
  await expect(dialog).toContainText('nothing happens until you approve');
  await expect(dialog).toContainText('What they can ask for: write drafts, change labels, and move mail to spam or the trash.');
  await expect(dialog).toContainText("Google's page asks to read, write and send your mail.");
  await dialog.getByRole('button', { name: 'Cancel' }).click();
  await expect(asks(page, 'Gmail')).not.toBeChecked();
  expect(requests).toEqual([]);

  await asks(page, 'Gmail').click();
  await dialog.getByRole('button', { name: 'Open the sign-in page' }).click();
  await expect(dialog.getByRole('status')).toContainText('Waiting for you to sign in');
  // Off until the browser came back from it, and off when the wider permission was not given.
  finish('gmail', { error: 'Agents still cannot change anything in Gmail: the sign-in page did not allow it.' });
  await expect(dialog.getByRole('alert')).toHaveText('Agents still cannot change anything in Gmail: the sign-in page did not allow it.');
  await dialog.getByRole('button', { name: 'Try again' }).click();
  await expect(dialog.getByRole('status')).toBeVisible();
  finish('gmail', { writes: true, wider: ['mail.modify'], asks_changes: false });
  await expect(dialog).toBeHidden();
  await expect(asks(page, 'Gmail')).toBeChecked();
  await expect(mail).toContainText('You approve each change');
  await expect(mail).not.toContainText('still allows changes');

  await asks(page, 'Gmail').click();
  await expect(asks(page, 'Gmail')).not.toBeChecked();
  await expect(mail).toContainText('Google still allows changes with this sign-in, but Istaryo lets agents make none. To give that up there too, sign out and sign in again.');
  // The sign-in allows it already, so there is no page to open.
  await asks(page, 'Gmail').click();
  await expect(dialog).toContainText('Your sign-in allows it already.');
  await dialog.getByRole('button', { name: 'Let them ask' }).click();
  await expect(dialog).toBeHidden();
  await expect(asks(page, 'Gmail')).toBeChecked();
  expect(requests).toEqual([true, true, false, true].map(on => ({ method: 'PUT', path: '/gmail/changes', body: { on } })));
});

test('a server is asked for the permissions the person ticks, and its reading ones stay', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const { requests, finish } = await connectors(page, { rows: [row({ id: 'notes', name: 'Notes', kind: 'server', url: 'https://notes.example/mcp', ready: true,
    changes: 'What the server does not mark as reading', scopes: ['notes:read'], offered: ['notes:read', 'notes:write', 'admin'], granted: ['notes:read'], adds: ['notes:write'] })] });
  await page.goto('/connectors/');
  await asks(page, 'Notes').click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByRole('checkbox', { name: 'notes:read' })).toBeChecked();
  await expect(dialog.getByRole('checkbox', { name: 'notes:write' })).toBeChecked();
  await expect(dialog.getByRole('checkbox', { name: 'admin' })).not.toBeChecked();
  await dialog.getByRole('button', { name: 'Open the sign-in page' }).click();
  await expect(dialog.getByRole('status')).toBeVisible();
  finish('notes', { writes: true, granted: ['notes:read', 'notes:write'], wider: ['notes:write'] });
  await expect(dialog).toBeHidden();
  await expect(asks(page, 'Notes')).toBeChecked();
  expect(requests).toEqual([{ method: 'PUT', path: '/notes/changes', body: { on: true, scopes: ['notes:read', 'notes:write'] } }]);
});

test('the page fits a phone', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await base(page, { mode: 'simple', tutorials: false });
  await connectors(page, { workspaces: 2, elsewhere: [{ name: 'A second mailbox with a long name', workspace: 'a-workspace-with-a-long-name', google_client: OTHER }], rows: [row({ ready: true, google_client: '123456789012-abcdefghijklmnopqrstuvwxyz012345.apps.googleusercontent.com' }), row({ id: 'notes', name: 'A server with quite a long name of its own', kind: 'server', ready: true, wider: ['notes:write'], url: 'https://a-long-host-name.example.org/some/longer/path/mcp', granted: ['notes:read', 'calendar.events.freebusy:read'] })] });
  await page.goto('/connectors/');
  await expect(page.getByRole('listitem').filter({ hasText: 'A server with' })).toContainText('The server still allows changes with this sign-in');
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});

// A connector another device signed in to (ADR 0685): agents here read it, and the page only says where it is.
test('connectors of paired devices say where they are signed in and whether they can be read now', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await base(page, { mode: 'simple', tutorials: false });
  const there = (id: string, name: string, rest: Record<string, unknown> = {}) => ({ id, name, kind: 'server', ready: true, device: 'Study laptop', online: true, ...rest });
  const paired = [there('gmail@study-laptop', 'Gmail', { kind: 'gmail' }), there('notes@study-laptop', 'Notes', { ready: false }),
    there('papers@workshop', 'Papers with quite a long name of their own', { online: false, device: 'a-device-with-a-long-name-of-its-own' })];
  await connectors(page, { paired, lent_to: ['Workshop'] });
  await page.goto('/connectors/');
  const list = page.getByRole('region', { name: 'On your other devices' }).getByRole('listitem');
  await expect(list).toHaveCount(3);
  await expect(list.nth(0)).toContainText('Connected');
  await expect(list.nth(0)).toContainText('Signed in on Study laptop. Your agents here read it while that device is on.');
  await expect(list.nth(1)).toContainText('Not signed in');
  await expect(list.nth(1)).toContainText('Sign in on Study laptop for your agents to read it.');
  await expect(list.nth(2)).toContainText('Out of reach');
  await expect(list.nth(2)).toContainText('which is not connected now. Wake it for your agents to read this.');
  // Only the device that signed in can end or share it, and with nothing here there is nothing to lend.
  await expect(list.getByRole('button')).toHaveCount(0);
  await expect(page.getByText('No connectors yet')).toBeVisible();
  await expect(page.getByText('through this device')).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});

test('the page names the devices whose agents may read its connectors, with the way to Devices', async ({ page }) => {
  await base(page, { mode: 'simple', tutorials: false });
  await connectors(page, { rows: [row({ ready: true, google_client: CLIENT })], lent_to: ['Study laptop', 'Workshop'] });
  await page.goto('/connectors/');
  await expect(page.getByText('Agents on Study laptop and Workshop may read this one through this device.')).toBeVisible();
  await expect(page.getByRole('region', { name: 'On your other devices' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Change it under Devices' })).toHaveAttribute('href', '/sync/');
});
