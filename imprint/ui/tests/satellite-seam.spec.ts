import { expect, test, type Page } from '@playwright/test';
import { fakePhone } from './phone-fixtures';

// The data seam (ADR 0549): the desktop's own page components render in
// Ranyar on the phone's views, and nothing on the phone page asks a laptop's /api.
test.use({ viewport: { width: 1500, height: 900 } });

const now = Math.floor(Date.now() / 1000);
const month = (back: number) => {
  const at = new Date();
  at.setDate(1);
  at.setMonth(at.getMonth() - back);
  return `${at.getFullYear()}-${String(at.getMonth() + 1).padStart(2, '0')}`;
};

/** read/summary as the phone answers it: the summary it kept from the paired laptop. */
const kept = (total: number) => ({
  state: 'kept', received_at: now - 7200, reason: 'Workstation is not reachable.',
  summary: {
    device: 'Workstation', built_at: now - 7300, total, added_7d: 120, project_count: 12, source_count: 340,
    topic_count: 57, lang_count: 9, timeline: [3, 2, 1, 0].map(back => ({ month: month(back), count: 100 * (4 - back) })),
    recent: [{ title: 'harbor/README.md', project: 'harbor', kind: 'document', time: now - 600, memories: 4 }],
  },
});

async function open(page: Page, summary: unknown) {
  const views: Record<string, unknown> = {
    status: { pairs: [{ name: 'Workstation', workspace: 'team', last: now - 120, error: '', active: false }], pairing: {}, push: null },
    live: [], needs: [], summary,
  };
  const phone = await fakePhone(page, views);
  await page.goto('/satellite/#dashboard=unlock');
  await expect(page.getByRole('heading', { name: 'Ranyar', level: 1 })).toBeVisible();
  return { ...phone, views };
}

test('Home shows the laptop memory in the desktop MemoryHero and StatTiles, read from the phone', async ({ page }) => {
  const phone = await open(page, kept(48213));
  const memory = page.getByRole('region', { name: 'Memory' });
  await expect(memory.getByRole('heading', { name: 'Memories' })).toBeVisible();
  await expect(memory.getByText('48,213', { exact: true })).toBeVisible();
  await expect(memory.getByText('+120')).toBeVisible();
  for (const [label, value] of [['Projects', '12'], ['Sources', '340'], ['Topics', '57']]) {
    await expect(memory.getByText(label, { exact: true })).toBeVisible();
    await expect(memory.getByText(value, { exact: true })).toBeVisible();
  }
  expect(phone.asked).toContain('read/summary');
  // useCached on the phone never asks which workspace is active, polls the queue or opens /api/stream.
  await page.waitForTimeout(2500);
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
