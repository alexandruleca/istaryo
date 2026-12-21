import { expect, test, type Page } from '@playwright/test';
import { fakePhone } from './phone-fixtures';

// The data seam (ADR 0554): the desktop's own page components render in
// Ranyar on the phone's views, and nothing on the phone page asks a laptop's /api.
test.use({ viewport: { width: 1500, height: 900 } });

const now = Math.floor(Date.now() / 1000);
const month = (back: number) => {
  const at = new Date();
  at.setDate(1);
  at.setMonth(at.getMonth() - back);
  return `${at.getFullYear()}-${String(at.getMonth() + 1).padStart(2, '0')}`;
};

/** read/summary as the phone answers it (satellite_home.summary): the laptop's flat summary, with
 * exactly the keys _laptop_summary keeps, inside the phone's `state` and `received_at`. Each count
 * differs from every other number on the page, so a count shown in the wrong place fails. The laptop
 * says its snapshot is stale; the phone's answer must not be asked for again because of that. */
const kept = (total: number) => ({
  state: 'kept', received_at: now - 7200, reason: 'Workstation is not reachable.',
  summary: {
    device: 'Workstation', built_at: now - 7300, stale: true, total, added_7d: 120, project_count: 12, source_count: 340,
    topic_count: 57, lang_count: 9, timeline: [3, 2, 1, 0].map(back => ({ month: month(back), count: 100 * (4 - back) + 1 })),
    recent: [{ title: 'Launch plan', project: 'harbor', kind: 'conversation', time: now - 600, memories: 4 },
      { title: 'README.md', project: 'harbor', kind: 'document', time: now - 900, memories: 2 }],
  },
});

async function open(page: Page, summary: unknown) {
  const views: Record<string, unknown> = {
    status: { pairs: [{ name: 'Workstation', workspace: 'team', last: now - 120, error: '', active: false }], pairing: {}, push: null },
    live: [], needs: [], summary,
  };
  const phone = await fakePhone(page, views);
  await page.goto('/satellite/#dashboard=unlock');
  await expect(page.getByRole('heading', { name: 'Home', level: 1, exact: true })).toBeVisible();
  return { ...phone, views };
}

test('Home shows the laptop memory in the desktop MemoryHero and StatTiles, read from the phone', async ({ page }) => {
  const phone = await open(page, kept(48213));
  const memory = page.getByRole('region', { name: 'Memory' });
  await expect(memory.getByRole('heading', { name: 'Memories' })).toBeVisible();
  await expect(memory.getByText('48,213', { exact: true })).toBeVisible();
  await expect(memory.getByText('+120')).toBeVisible();
  // Each tile shows its own count, not a neighbour's.
  for (const [label, value] of [['Projects', '12'], ['Sources', '340'], ['Topics', '57']]) {
    await expect(memory.getByText(label, { exact: true }).locator('xpath=ancestor::div[1]')).toContainText(value);
  }
  await expect(memory.getByText('9', { exact: true })).toHaveCount(0);
  // The timeline: one column per month, oldest first, the newest month's count in the readout.
  const months = memory.getByRole('table', { name: 'Memories added per month' }).getByRole('row');
  await expect(months).toHaveCount(5);
  await expect(months.nth(1)).toContainText('101');
  await expect(months.nth(4)).toContainText('401');
  await expect(memory.locator('figcaption')).toContainText(/401 in \w+ \d{4} so far/);
  // A stale laptop snapshot does not make the page ask the phone again every few seconds, and useCached
  // on the phone never asks which workspace is active, polls the queue or opens /api/stream.
  await page.waitForTimeout(4500);
  expect(phone.asked.filter(path => path === 'read/summary')).toHaveLength(1);
  expect(phone.laptop).toEqual([]);
});

test('without a kept summary Home shows none, and a finished exchange reads it again', async ({ page }) => {
  const phone = await open(page, { state: 'none', reason: 'No laptop has sent its memory summary to this phone yet.' });
  await expect.poll(() => phone.asked.filter(path => path === 'read/summary').length).toBe(1);
  await expect(page.getByRole('heading', { name: 'Your devices' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Memory' })).toHaveCount(0);
  // A sync exchange finishes: the status poll reports it, and the seam's cached reads refresh.
  phone.views.summary = kept(5);
  phone.views.status = { pairs: [{ name: 'Workstation', workspace: 'team', last: now, error: '', active: false }], pairing: {}, push: null };
  await expect(page.getByRole('region', { name: 'Memory' }).getByText('5', { exact: true })).toBeVisible();
  expect(phone.laptop).toEqual([]);
});
