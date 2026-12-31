import { expect, test, type Page } from '@playwright/test';
import { answerNative, expectTouchTargets, type NativePayload } from './satellite-fixtures';
import { NOW, openArtifact, phoneArtifacts, type FakeArtifact, type FakeLink } from './satellite-artifacts-fixtures';

// An Artifact's Public links in Ranyar (ADR 0711): the dashboard's dialogs over the phone's data. A laptop makes a link,
// which only Android asks it for once the PIN counts; the page reads an address only for the link the person copies or shares.

const SIZES = { phone: { width: 412, height: 915 }, tablet: { width: 1500, height: 900 } } as const;
const LAPTOP = { host: 'quentistaryo.com', reason: '', default_hours: 24, max_hours: 168, viewer_mode: 'external', viewer_host: 'quentistaryo.com',
  device: 'Studio PC', fingerprint: 'aaaaaaaa', pair: 'pair-1' };
const NONE = { host: null, default_hours: 24, max_hours: 168, reason: 'Studio PC is offline. Start Istaryo there and check its connection.\n'
  + 'MacBook runs an earlier Istaryo, which makes no Public links for this device. Update Istaryo there.' };
const address = (link: string) => `https://quentistaryo.com/${link}#key-of-${link}`;

const roadmap = (links: FakeLink[] = []): FakeArtifact => ({
  id: 'A-r7k2m', title: 'Q1 roadmap', description: 'What the first quarter brings.', kind: 'page', project: 'tidewater', comments: [], links,
  versions: [
    { id: 'vpage00002x', number: 2, note: 'December numbers', files: { 'index.html': '<!DOCTYPE html><body><h1>Roadmap</h1></body>' } },
    { id: 'vpage00001x', number: 1, note: 'First draft', files: { 'index.html': '<!DOCTYPE html><body><h1>Draft</h1></body>' } },
  ],
});

/** Opens the Artifact. `host` answers what the laptops can do and `reply` a share, as Android gives it: null for a PIN
 * that was not entered. `asked` holds every request about links with its body, `made` and `sent` what Android got;
 * `sync` finishes an exchange, after which the page reads the Artifact again. */
async function open(page: Page, size: keyof typeof SIZES, artifact: FakeArtifact, options: {
  host?: (body: Record<string, unknown>) => object; reply?: (payload: NativePayload) => unknown;
} = {}) {
  await page.setViewportSize(SIZES[size]);
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write']);
  const asked: [string, Record<string, unknown>][] = [], made: NativePayload[] = [], sent: string[] = [];
  let last = NOW - 120;
  page.on('dialog', async (dialog) => {
    if (dialog.message() === 'share-link') sent.push(dialog.defaultValue());
    if (dialog.message() !== 'agent') return dialog.accept('');
    const payload = JSON.parse(dialog.defaultValue()) as NativePayload;
    made.push(payload);
    await answerNative(dialog, options.reply ? options.reply(payload) : {
      device: 'Studio PC', created: { link: 'new1', url: address('new1'), version: payload.body.version, number: 2,
        expires_at: NOW + 3600 * Number(payload.body.hours), artifact: artifact.id },
    });
  });
  const { writes } = await phoneArtifacts(page, [artifact], {
    status: () => ({ pairs: [{ name: 'Studio PC', workspace: 'team', last, error: '', active: false }], pairing: {}, push: null }),
    'artifact-share': (body: Record<string, unknown>) => { asked.push(['share', body]); return options.host ? options.host(body) : LAPTOP; },
    'artifact-link': (body: Record<string, string>) => {
      asked.push(['link', body]);
      if (body.link === 'other') throw Error('It opens in a viewer that this device does not know. Copy it on the laptop that made it.');
      return { url: address(body.link) };
    },
    'artifact-unshare': (body: Record<string, string>) => { artifact.links!.find(({ link }) => link === body.link)!.revoked = true; },
  });
  await openArtifact(page, artifact.title);
  return { asked, made, sent, writes, sync: () => { last += 60; }, share: page.getByRole('button', { name: /^Share/ }), dialog: page.getByRole('dialog', { name: /Share v|is shared|Public links/ }) };
}

const clipboard = (page: Page) => page.evaluate(() => navigator.clipboard.readText());

for (const size of ['phone', 'tablet'] as const) {
  test(`on a ${size} a new link to the Version shown takes the PIN, and its address can be copied and shared`, async ({ page }) => {
    const artifact = roadmap();
    const { asked, made, sent, writes, share, dialog } = await open(page, size, artifact);
    await expectTouchTargets(page.locator('[data-artifact-viewer] header'));
    await share.click();
    await expect(dialog).toContainText('Share v2 of “Q1 roadmap”');
    await expect(dialog).toContainText('Anyone with the link can open it');
    await expect(dialog).toContainText('Studio PC makes the link. Ranyar may ask for your PIN first.');
    expect(asked).toEqual([['share', { id: 'A-r7k2m', version: 'vpage00002x', fresh: false }]]);
    await expect(dialog.getByRole('button', { name: '24 hours' })).toHaveAttribute('aria-pressed', 'true');
    await expect(dialog.getByRole('button', { name: /hour|days/ })).toHaveCount(5);
    await expect(dialog.getByRole('textbox'), 'no preview, no name').toHaveCount(0);
    await expect(dialog.getByRole('checkbox')).toHaveCount(0);
    await expectTouchTargets(dialog);

    await dialog.getByRole('button', { name: '3 days' }).click();
    expect(made).toEqual([]);
    await dialog.getByRole('button', { name: 'Create the link' }).click();
    await expect(dialog).toContainText('v2 is shared');
    expect(made).toEqual([{ op: 'artifact-share', fingerprint: 'aaaaaaaa',
      body: { pair: 'pair-1', artifact: 'A-r7k2m', version: 'vpage00002x', hours: 72 } }]);
    expect(writes, 'the page itself asks nobody to make a link').toEqual([]);
    await expect(dialog.getByRole('textbox', { name: 'Public link' })).toHaveValue(address('new1'));
    await expect(dialog).toContainText('Expires in 3 d');
    await expectTouchTargets(dialog);
    await dialog.getByRole('button', { name: 'Copy' }).click();
    await expect(page.getByText('Public link copied')).toBeVisible();
    expect(await clipboard(page)).toBe(address('new1'));
    await dialog.getByRole('button', { name: 'Share', exact: true }).click();
    await expect.poll(() => sent).toEqual([address('new1')]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(SIZES[size].width);

    // Its record comes with the next exchange; the list says so until then.
    await dialog.getByRole('button', { name: 'Public links' }).click();
    await expect(dialog).toContainText('The link to v2 you just made shows here once this device has synced with Studio PC.');
    await expect(dialog).not.toContainText('No Version of it has been shared yet');
  });
}

test('without the PIN nothing is made and nothing is said, and a lost answer says that nobody knows', async ({ page }) => {
  const replies: unknown[] = [null, { error: 'Studio PC did not answer, so the link may or may not have been made.', unanswered: true }];
  const { made, share, dialog } = await open(page, 'phone', roadmap(), { reply: () => replies.shift() });
  await share.click();
  const create = dialog.getByRole('button', { name: 'Create the link' });
  await create.click();
  await expect.poll(() => made.length).toBe(1);
  await expect(create).toBeEnabled();
  await expect(dialog.getByRole('alert').filter({ hasText: 'Could not' })).toHaveCount(0);
  await create.click();
  await expect(dialog).toContainText('Could not share it: Studio PC did not answer, so the link may or may not have been made.');
  await expect(create).toBeEnabled();
});

test('a Version that arrives while the PIN is entered changes neither what is shared nor what is said about it', async ({ page }) => {
  const artifact = roadmap();
  let entered = () => {};
  const { made, sync, share, dialog } = await open(page, 'phone', artifact, {
    reply: ({ body }) => new Promise((resolve) => {
      entered = () => resolve({ device: 'Studio PC', created: { link: 'new1', url: address('new1'), version: body.version, number: 2, expires_at: NOW + 86400 } });
    }),
  });
  await share.click();
  await dialog.getByRole('button', { name: 'Create the link' }).click();
  await expect.poll(() => made.length).toBe(1);
  artifact.versions.unshift({ id: 'vpage00003x', number: 3, files: { 'index.html': '<!DOCTYPE html><body><h1>January</h1></body>' } });
  sync();
  await expect(page.locator('[data-artifact-viewer] header')).toContainText('v3');
  await expect(dialog).toContainText('Share v2 of “Q1 roadmap”');
  entered();
  await expect(dialog).toContainText('v2 is shared');
  await expect(dialog.getByRole('textbox', { name: 'Public link' })).toHaveValue(address('new1'));
  expect(made.map(({ body }) => body.version)).toEqual(['vpage00002x']);
  await dialog.getByRole('button', { name: 'Public links' }).click();
  await expect(dialog.getByRole('button', { name: 'New link to v3' }), 'the next one is for what is shown now').toBeVisible();
});

test('a Version whose files go while it is open shows its old links and offers no new one', async ({ page }) => {
  const artifact = roadmap([{ link: 'old', version: 'vpage00001x', revoked: true }]);
  const { asked, sync, share, dialog } = await open(page, 'phone', artifact);
  await page.getByRole('combobox', { name: /Version 2.*choose another/ }).click();
  await page.getByRole('option', { name: /First draft/ }).click();
  await expect(page.locator('[data-artifact-viewer] header')).toContainText('v1');
  artifact.versions[1].pruned = true;
  sync();
  await expect(page.getByText('v1 was pruned')).toBeVisible();
  await share.click();
  await expect(dialog).toContainText('Public links of “Q1 roadmap”');
  await expect(dialog.getByRole('listitem', { name: 'Link to v1, revoked' })).toBeVisible();
  await expect(dialog.getByRole('button', { name: /^New link/ })).toHaveCount(0);
  expect(asked).toEqual([]);
});

test('when no laptop can make a link, each says why on a line of its own, and Check again has them ask their relay', async ({ page }) => {
  const answers: object[] = [NONE, LAPTOP];
  const { asked, made, share, dialog } = await open(page, 'phone', roadmap(), { host: () => answers.shift()! });
  await share.click();
  await expect(dialog).toContainText('Public links are not available');
  const lines = dialog.getByText('Studio PC is offline.');
  expect((await lines.innerText()).split('\n')).toEqual(NONE.reason.split('\n'));
  await expect(dialog.getByRole('button', { name: 'Create the link' })).toBeDisabled();
  await dialog.getByRole('button', { name: 'Check again' }).click();
  await expect(dialog.getByRole('button', { name: 'Create the link' })).toBeEnabled();
  expect(asked.map(([, body]) => body.fresh)).toEqual([false, true]);
  expect(made).toEqual([]);
});

test('the live links open first, an address is read only for the link that is copied or shared, and Revoke takes no PIN', async ({ page }) => {
  const artifact = roadmap([{ link: 'one', version: 'vpage00002x', views: 3 }, { link: 'other', version: 'vpage00001x' },
    { link: 'old', version: 'vpage00001x', revoked: true }]);
  const { asked, made, sent, writes, share, dialog } = await open(page, 'phone', artifact);
  await expect(share).toHaveAccessibleName('Share, 2 live');
  await share.click();
  await expect(dialog).toContainText('Public links of “Q1 roadmap”');
  const row = (name: string) => dialog.getByRole('listitem', { name });
  await expect(row('Link to v2, live')).toContainText('3 views');
  await expect(row('Link to v1, revoked').getByRole('button')).toHaveCount(0);
  await expectTouchTargets(dialog);
  expect(asked, 'the list holds no address').toEqual([]);

  await row('Link to v2, live').getByRole('button', { name: 'Copy' }).click();
  await expect(page.getByText('Public link copied')).toBeVisible();
  expect(await clipboard(page)).toBe(address('one'));
  await row('Link to v2, live').getByRole('button', { name: 'Share' }).click();
  await expect.poll(() => sent).toEqual([address('one')]);
  await row('Link to v1, live').getByRole('button', { name: 'Copy' }).click();
  await expect(page.getByText('Copy it on the laptop that made it.')).toBeVisible();
  expect(asked.map(([what, body]) => [what, body.link])).toEqual([['link', 'one'], ['link', 'one'], ['link', 'other']]);

  await row('Link to v2, live').getByRole('button', { name: 'Revoke' }).click();
  const sure = page.getByRole('alertdialog');
  await expect(sure).toContainText('Your laptops stop serving it when the revocation reaches them');
  await expect(sure).not.toContainText('This device stops');
  await sure.getByRole('button', { name: 'Revoke' }).click();
  await expect(page.getByText('Revoked the link to v2')).toBeVisible();
  await expect(row('Link to v2, revoked')).toBeVisible();
  expect([writes, made]).toEqual([[['artifact-unshare', { id: 'A-r7k2m', link: 'one' }]], []]);

  await dialog.getByRole('button', { name: 'New link to v2' }).click();
  await expect(dialog).toContainText('Share v2 of “Q1 roadmap”');
});
