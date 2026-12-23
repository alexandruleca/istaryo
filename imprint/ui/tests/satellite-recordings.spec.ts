import { expect, test, type Page } from '@playwright/test';
import { fakePhone } from './phone-fixtures';

// Ranyar's Recordings on the desktop Recordings page's body (T-w5ck9): the
// desktop's list and transcript dialog over the phone's own recordings, the
// phone's recorder, and Listen and Download from the audio route that serves a
// recording's own file (ADR 0562). Nothing on the phone page asks a laptop's /api.

const SIZES = { landscape: { width: 1500, height: 900 }, phone: { width: 412, height: 915 } } as const;
const started = Math.floor(new Date('2026-12-18T09:30:00').getTime() / 1000);
const ID = { standup: 'a'.repeat(32), retro: 'b'.repeat(32), muted: 'c'.repeat(32), live: 'd'.repeat(32), update: 'e'.repeat(32) };
const address = (id: string) => `/recording-audio/${'0'.repeat(64)}/${id}`;
const row = (id: string, title: string, fields: Record<string, unknown> = {}) => ({
  id, title, project: 'orchard-api', status: 'ready', started_at: started, duration: 754, error: '', audio_bytes: 2_900_000,
  transcript: true, speakers: ['Speaker 2', 'You'], transcriber: 'Studio PC', takes_recordings: true, audio: address(id), ...fields,
});
/** read/recordings as satellite_http answers it: each recording's project and audio address, and the laptops that take recordings. */
const LISTED = {
  recordings: [
    row(ID.live, 'Kitchen planning', { status: 'recording', started_at: Math.floor(Date.now() / 1000) - 75, duration: 0,
      audio_bytes: 40_000, transcript: false, speakers: [], audio: '' }),
    row(ID.standup, 'Standup'),
    row(ID.retro, 'Retro', { status: 'stopped', duration: 1820, transcript: false, speakers: [], transcriber: 'Old laptop',
      takes_recordings: false }),
    row(ID.muted, 'Supplier call', { project: 'harbor', status: 'failed', error: 'Audio ingestion is off; enable audio.enabled in Settings',
      transcript: false, speakers: [] }),
    row(ID.update, 'Quick update', { duration: 20 }),
  ],
  devices: [{ fingerprint: 'fp-studio', name: 'Studio PC' }],
};
/** read/recording: the transcript by speaker, as segments.json holds it with the speakers' current names. */
const DETAIL = { ...LISTED.recordings[1], text: '', parts: [{ speaker: 'You', start: 1, text: 'Morning.' },
  { speaker: 'Speaker 2', start: 4, text: 'Ship the relay fix today?' }, { speaker: 'You', start: 9.5, text: 'Yes, after the review.' }] };

async function open(page: Page, listed: unknown = LISTED) {
  const views: Record<string, unknown> = {
    status: { pairs: [{ name: 'Studio PC', workspace: 'team', last: started, error: '', active: false }], pairing: {}, push: null },
    live: [], needs: [], home: { device: 'Studio PC', cloud: null, keeps: true }, chats: { device: 'Studio PC', home: [], phone: [] },
    shares: [], artifacts: [], recordings: listed, recording: DETAIL,
  };
  const phone = await fakePhone(page, views);
  await page.goto('/satellite/#dashboard=unlock');
  await expect(page.getByRole('heading', { name: page.viewportSize()!.width >= 768 ? 'Home' : 'Ranyar', level: 1 })).toBeVisible();
  if (page.viewportSize()!.width >= 1024) {
    await page.getByRole('complementary').getByRole('button', { name: /^Recordings(,|$)/ }).click();
  } else {
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'More', exact: true }).click();
    await page.getByRole('navigation', { name: 'More pages' }).getByRole('button', { name: /^Recordings(,|$)/ }).click();
  }
  await expect(page.getByRole('heading', { name: /^Recordings ?\d*$/, level: 1 })).toBeVisible();
  return { ...phone, views };
}

for (const [size, viewport] of Object.entries(SIZES)) {
  test.describe(`Recordings at ${size} size`, () => {
    test.use({ viewport, hasTouch: true });

    test('the desktop list shows each recording\'s title, project, length and state, and opens the transcript dialog', async ({ page }) => {
      const phone = await open(page);
      if (size === 'landscape') await expect(page.getByRole('heading', { name: 'Recordings 5', level: 1 })).toBeVisible();
      await expect(page.getByRole('listitem', { name: 'Quick update' })).toContainText('20 s · orchard-api');
      const standup = page.getByRole('listitem', { name: 'Standup' });
      await expect(standup).toContainText('Transcribed');
      await expect(standup).toContainText('13 min · orchard-api');
      // How many memories it made only the laptop knows.
      await expect(standup).not.toContainText('memories');
      const retro = page.getByRole('listitem', { name: 'Retro' });
      await expect(retro).toContainText('Waiting to transcribe');
      await expect(retro).toContainText('30 min · orchard-api');
      await expect(retro.getByRole('status')).toHaveText(/^Old laptop does not sync recordings/);
      const muted = page.getByRole('listitem', { name: 'Supplier call' });
      await expect(muted).toContainText('Failed');
      await expect(muted.getByRole('alert')).toHaveText('Audio ingestion is off; enable audio.enabled in Settings');
      // The phone records it: never interrupted, stopped on the recorder card, and deleted only where its memories are.
      const live = page.getByRole('listitem', { name: 'Kitchen planning' });
      await expect(live).toContainText('Recording');
      await expect(live.getByRole('button')).toHaveCount(0);
      await expect(page.getByRole('button', { name: 'Stop recording' })).toBeVisible();
      await expect(page.getByRole('button', { name: /^Delete (Standup|Retro|Supplier call)$/ })).toHaveCount(0);

      await standup.getByRole('button', { name: 'Transcript' }).click();
      const dialog = page.getByRole('dialog', { name: 'Standup' });
      await expect(dialog).toContainText('You (00:00:01): Morning.');
      await expect(dialog).toContainText('Speaker 2 (00:00:04): Ship the relay fix today?');
      await expect(dialog.getByRole('button', { name: 'Save names' })).toHaveCount(0);  // renaming is the laptop's
      await page.keyboard.press('Escape');
      await expect(dialog).toHaveCount(0);

      // Listen plays the phone's own file, and Download saves it, from the address the list gave.
      await standup.getByRole('button', { name: 'Listen' }).click();
      await expect(standup.locator('audio')).toHaveAttribute('src', address(ID.standup));
      await expect(standup.getByRole('link', { name: 'Download' })).toHaveAttribute('href', `${address(ID.standup)}?download=1`);
      // A link, as tall as the frame makes every button.
      expect((await standup.getByRole('link', { name: 'Download' }).boundingBox())!.height).toBeGreaterThanOrEqual(44);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(viewport.width);
      expect(phone.writes).toEqual([]);
      expect(phone.laptop).toEqual([]);
    });

    test('Download saves the audio from the route, which names the file after the recording', async ({ page }) => {
      // satellite_audio answers it as an attachment named after the title (tests/test_android_satellite.py),
      // which the Android host saves in Downloads.
      const phone = await open(page);
      const download = page.waitForEvent('download');
      await page.getByRole('listitem', { name: 'Standup' }).getByRole('link', { name: 'Download' }).click();
      expect(new URL((await download).url()).pathname + new URL((await download).url()).search).toBe(`${address(ID.standup)}?download=1`);
      expect(phone.laptop).toEqual([]);
    });

    test('Transcribe again asks for a fresh pass on ready and failed recordings without asking for consent again', async ({ page }) => {
      const phone = await open(page);
      const prompts: string[] = [];
      page.on('dialog', dialog => { prompts.push(dialog.message()); void dialog.dismiss(); });
      const standup = page.getByRole('listitem', { name: 'Standup' });
      const failed = page.getByRole('listitem', { name: 'Supplier call' });
      await expect(standup.getByRole('status')).toContainText('Studio PC');
      phone.views.recordings = { ...LISTED, recordings: LISTED.recordings.map(r => r.id === ID.standup
        ? { ...r, status: 'stopped', retry_pending: true } : r) };
      await standup.getByRole('button', { name: 'Transcribe again' }).tap();
      await expect(standup.getByRole('status')).toContainText('Waiting for Studio PC');
      await expect(standup.getByRole('button', { name: 'Transcribe again' })).toHaveCount(0);
      await expect(standup.getByRole('button', { name: 'Transcript' })).toBeVisible();
      await failed.getByRole('button', { name: 'Transcribe again' }).tap();
      await expect.poll(() => phone.writes).toEqual([['transcriber', { id: ID.standup }], ['transcriber', { id: ID.muted }]]);
      expect(prompts).toEqual([]);
      expect(phone.laptop).toEqual([]);
    });

    test('Transcribe again names a laptop, and Delete audio asks first and keeps the transcript', async ({ page }) => {
      const phone = await open(page);
      await expect(page.getByRole('listitem', { name: 'Kitchen planning' }).getByRole('button', { name: 'Transcribe again' })).toHaveCount(0);
      await page.getByRole('listitem', { name: 'Retro' }).getByRole('button', { name: 'Transcribe again' }).click();
      await expect.poll(() => phone.writes).toEqual([['transcriber', { id: ID.retro }]]);

      const standup = page.getByRole('listitem', { name: 'Standup' });
      await standup.getByRole('button', { name: 'Delete audio' }).click();
      const ask = page.getByRole('alertdialog', { name: 'Delete the audio?' });
      await expect(ask).toContainText('The transcript and its memories stay; the recording can no longer be played or transcribed again.');
      await ask.getByRole('button', { name: 'Cancel' }).click();
      await expect(ask).toHaveCount(0);
      expect(phone.writes).toEqual([['transcriber', { id: ID.retro }]]);

      // satellite_http's delete-audio removes the file and keeps the transcript.
      const listed = LISTED.recordings.map(r => r.id === ID.standup ? { ...r, audio_bytes: 0, audio: '' } : r);
      phone.views.recordings = { ...LISTED, recordings: listed };
      await standup.getByRole('button', { name: 'Delete audio' }).click();
      await ask.getByRole('button', { name: 'Delete' }).click();
      await expect.poll(() => phone.writes).toEqual([['transcriber', { id: ID.retro }], ['delete-audio', { id: ID.standup }]]);
      await expect(standup.getByRole('button', { name: 'Listen' })).toHaveCount(0);
      await expect(standup.getByRole('link', { name: 'Download' })).toHaveCount(0);
      await expect(standup.getByRole('button', { name: 'Delete audio' })).toHaveCount(0);
      await expect(standup.getByRole('button', { name: 'Transcribe again' })).toHaveCount(0);
      await standup.getByRole('button', { name: 'Transcript' }).click();
      await expect(page.getByRole('dialog', { name: 'Standup' })).toContainText('Yes, after the review.');
      expect(phone.laptop).toEqual([]);
    });
  });
}

test.describe('A retry needs a laptop that syncs recordings', () => {
  test.use({ viewport: SIZES.landscape, hasTouch: true });

  test('the tablet explains when no paired laptop takes recordings', async ({ page }) => {
    const phone = await open(page, { recordings: [row(ID.standup, 'Standup', { transcriber: '', takes_recordings: false })], devices: [] });
    await expect(page.getByRole('listitem', { name: 'Standup' }).getByRole('status')).toContainText('No paired laptop syncs recordings');
    await expect(page.getByRole('button', { name: 'Transcribe again' })).toHaveCount(0);
    expect(phone.writes).toEqual([]);
    expect(phone.laptop).toEqual([]);
  });

  test('the tablet offers a replacement when the named laptop no longer takes recordings', async ({ page }) => {
    const phone = await open(page, { ...LISTED, recordings: [row(ID.standup, 'Standup', { transcriber: 'Old laptop', takes_recordings: false })] });
    const standup = page.getByRole('listitem', { name: 'Standup' });
    await expect(standup.getByRole('status')).toContainText('Old laptop does not sync recordings');
    await standup.getByRole('combobox', { name: 'Transcribe on' }).tap();
    await page.getByRole('option', { name: 'Studio PC' }).tap();
    await expect.poll(() => phone.writes).toEqual([['transcriber', { id: ID.standup, fingerprint: 'fp-studio' }]]);
    expect(phone.laptop).toEqual([]);
  });
});

test.describe('Recordings with two laptops that take recordings', () => {
  test.use({ viewport: SIZES.phone, hasTouch: true });

  test('a recording that waits can be sent to the other laptop, and the recorder asks for consent first', async ({ page }) => {
    const devices = [{ fingerprint: 'fp-studio', name: 'Studio PC' }, { fingerprint: 'fp-mac', name: 'MacBook' }];
    const phone = await open(page, { ...LISTED, recordings: LISTED.recordings.slice(1), devices });
    const asked: [string, string][] = [];
    page.on('dialog', dialog => { asked.push([dialog.message(), dialog.defaultValue()]); void dialog.accept(''); });
    await page.getByRole('listitem', { name: 'Retro' }).getByRole('combobox', { name: 'Transcribe on' }).tap();
    await page.getByRole('option', { name: 'MacBook' }).tap();
    await expect.poll(() => phone.writes).toEqual([['transcriber', { id: ID.retro, fingerprint: 'fp-mac' }]]);
    await expect(page.getByText('MacBook transcribes it')).toBeVisible();

    await page.getByRole('textbox', { name: 'Recording title' }).fill('Planning');
    const start = page.getByRole('button', { name: 'Start recording' });
    await expect(start).toBeDisabled();
    await page.getByRole('checkbox', { name: 'Everyone in the room knows this meeting is being recorded.' }).click();
    await start.click();
    expect(asked).toEqual([['record', JSON.stringify({ title: 'Planning', consent: true })]]);
    await expect(page.getByRole('textbox', { name: 'Recording title' })).toHaveValue('');
    expect(phone.laptop).toEqual([]);
  });
});
