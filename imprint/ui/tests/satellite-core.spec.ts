import { expect, test, type Page } from '@playwright/test';
import { fakePhone } from './phone-fixtures';

// Ranyar's Core memories (T-k8fzr): from 768 px the desktop's Core memories
// page on the phone's synced core memories, through the data seam (ADR 0556).
// The tablet decides locally even while offline. A phone keeps its compact
// list and text editor. Neither asks a laptop's /api.

const now = Math.floor(Date.now() / 1000);
type Core = {
  id: string; text: string; kind: string; scope: string; state: string; tier: 'guideline' | 'record'; amends: string;
  covers: string[]; conflicts: { id: string; reason: string; resolution: string }[];
  evidence: { source?: string; project?: string; quote?: string }[]; origin: string;
  created_at: number; updated_at: number; approved_at: number | null; device: string;
};
let clock = now - 86400 * 30;
const core = (id: string, text: string, fields: Partial<Core> = {}): Core => {
  clock += 3600;
  const guideline = fields.tier !== 'record';
  return { id, text, kind: 'preference', scope: '*', state: 'active', tier: 'guideline', amends: '', covers: [], conflicts: [],
    evidence: [], origin: guideline ? 'organize' : 'agent', created_at: clock, updated_at: clock,
    approved_at: guideline && (fields.state ?? 'active') === 'active' ? clock : null, device: 'laptop', ...fields };
};
const record = (id: string, text: string, quote: string, fields: Partial<Core> = {}) => core(id, text, {
  tier: 'record', evidence: [{ source: `claude-code/2026-12-0${id.length}-session.jsonl`, project: 'orchard-web', quote }], ...fields,
});

/** Invented core memories with one of each kind of row the desktop page shows. */
function memories(): Core[] {
  return [
    record('r1', 'Asked for the result first in the release notes', 'result first, please'),
    record('r2', 'Prefers short answers when on the phone', 'keep it short on mobile'),
    record('r3', 'Trimmed the changelog to the essentials', 'cut the changelog down'),
    record('r5', 'Wants spaces for indentation everywhere', 'spaces, always'),
    record('r4', 'Wants tabs for indentation in Go code', 'gofmt uses tabs',
      { conflicts: [{ id: 'r5', reason: 'Tabs in Go against spaces everywhere', resolution: '' }] }),
    core('g1', 'Lead answers with the result, then the reasoning', { origin: 'user', covers: ['r1', 'r2'] }),
    core('g2', 'Commit only when I ask', { kind: 'instruction' }),
    core('g3', 'Use pnpm in this repository', { kind: 'instruction', scope: 'orchard-web' }),
    core('g4', 'Run the whole test suite before every push', { kind: 'instruction' }),
    core('p1', 'Keep release notes under 200 words', { state: 'proposed', covers: ['r3'] }),
    core('p2', 'Run the full test suite in CI, not before each push', {
      kind: 'instruction', state: 'proposed', amends: 'g4', covers: [],
      conflicts: [{ id: 'g4', reason: 'Newer statements say the suite runs in CI', resolution: '' }] }),
    core('x1', 'Always write documentation in British English', { state: 'retired' }),
  ];
}

const tokens = (text: string) => Math.ceil((text.length + 3) / 4);

/** read/core as the phone answers it (satellite_http.core): the desktop's /api/core shape. */
function view(list: Core[]) {
  const used = list.filter(m => m.tier === 'guideline' && m.state === 'active' && m.scope === '*').reduce((n, m) => n + tokens(m.text), 0);
  return { memories: list, projects: ['board-only', 'orchard-web'], budget: 3000, used,
    kinds: ['preference', 'instruction', 'fact'], max_text: 600 };
}

const STATUS = (last: number) => ({ pairs: [{ name: 'Studio PC', workspace: 'team', last, error: '', active: false }], pairing: {}, push: null });

/** The local writes the next read/core will see. A stale version refuses the whole change. */
async function open(page: Page) {
  const store = memories();
  const views: Record<string, unknown> = { status: STATUS(now - 120), live: [], needs: [], core: view(store) };
  const phone = await fakePhone(page, views);
  const saves: Record<string, unknown>[] = [];
  const resolutions: { id: string; keep: string }[] = [];
  const memory = (id: string) => store.find(m => m.id === id)!;
  await page.route('**/api/satellite/change/save-core', async route => {
    const body = route.request().postDataJSON();
    saves.push(body);
    const { id, version, ...fields } = body;
    const held = memory(id);
    if (version !== undefined && held.updated_at !== version) {
      return route.fulfill({ status: 400, json: { error: 'It changed after it was shown: read it again before you decide' } });
    }
    if (held?.amends && fields.state === 'active') memory(held.amends).state = 'retired';
    if (held?.amends && held.state === 'active' && fields.state === 'proposed') memory(held.amends).state = 'active';
    const saved = held ? Object.assign(held, fields, { updated_at: ++clock })
      : core(`n${store.length}`, body.text, { origin: 'user', ...fields });
    if (!held) store.push(saved);
    views.core = view(store);
    await route.fulfill({ json: saved });
  });
  await page.route('**/api/satellite/change/resolve-core', async route => {
    const { id, keep } = route.request().postDataJSON();
    resolutions.push({ id, keep });
    const newer = memory(id);
    const conflict = newer.conflicts[0];
    const earlier = memory(conflict.id);
    earlier.state = keep === 'newer' ? 'retired' : 'active';
    newer.state = keep === 'older' ? 'retired' : 'active';
    conflict.resolution = keep === 'open' ? '' : keep;
    views.core = view(store);
    await route.fulfill({ json: { changed: [newer, earlier] } });
  });
  await page.goto('/satellite/#dashboard=unlock');
  const width = page.viewportSize()!.width;
  await expect(page.getByRole('heading', { name: width >= 768 ? 'Home' : 'Ranyar', level: 1 })).toBeVisible();
  const reads = () => phone.asked.filter(path => path === 'read/core').length;
  return { ...phone, views, store, memory, saves, resolutions, reads };
}

/** Core memories: in the sidebar on a landscape tablet, through Menu in portrait, under More on a phone. */
async function coreMemories(page: Page) {
  const width = page.viewportSize()!.width;
  if (width >= 1024) {
    await page.getByRole('complementary').getByRole('button', { name: /^Core memories(,|$)/ }).click();
  } else if (width >= 768) {
    await page.getByRole('button', { name: 'Menu', exact: true }).click();
    await page.getByRole('dialog', { name: 'Menu' }).getByRole('button', { name: /^Core memories(,|$)/ }).click();
  } else {
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: /^More/ }).click();
    await page.getByRole('navigation', { name: 'More pages' }).getByRole('button', { name: /^Core memories(,|$)/ }).click();
  }
  await expect(page.getByRole('heading', { name: 'Core memories', level: 1 })).toBeVisible();
}

/** The selection boxes extend their hit area with ::after. */
const small = (page: Page) => page.locator('#satellite-page, [role=dialog], [data-sonner-toast]')
  .locator('button, select, [role=tab], [role=checkbox], input[type=search]').evaluateAll(elements =>
  elements.flatMap(element => {
    const box = element.getBoundingClientRect();
    if (!box.width || !box.height) return [];
    if (element.getAttribute('role') === 'checkbox') {
      const target = getComputedStyle(element, '::after');
      if (parseFloat(target.width) >= 44 && parseFloat(target.height) >= 44) return [];
    }
    return box.width < 43.5 || box.height < 43.5 ? [`${element.tagName} "${(element.getAttribute('aria-label') || element.textContent || '').trim().slice(0, 30)}"`] : [];
  }));

test.describe('on a landscape tablet', () => {
  test.use({ viewport: { width: 1500, height: 900 }, hasTouch: true });

  test('the page uses local projects for edits and a new guideline, and leaves source reading on the laptop', async ({ page }) => {
    const phone = await open(page);
    await coreMemories(page);
    await expect(page.getByRole('heading', { level: 1 })).toHaveCount(1);
    await expect(page.getByRole('note')).toHaveCount(0);
    await expect(page.getByTitle('Changes on your laptop')).toHaveCount(0);
    const used = tokens('Lead answers with the result, then the reasoning') + tokens('Commit only when I ask')
      + tokens('Run the whole test suite before every push');
    await expect(page.getByText(`${used} used by the guidelines for every project`)).toBeVisible();
    for (const [name, count] of [['Conflicts', 2], ['Guidelines', 4], ['Proposed', 1], ['Recorded', 5], ['Retired', 1]] as const) {
      await expect(page.getByRole('tab', { name: `${name}, ${count}` })).toBeVisible();
    }
    await page.getByRole('tab', { name: 'Guidelines, 4' }).click();
    const lead = page.getByRole('listitem', { name: 'Lead answers with the result, then the reasoning' });
    await lead.getByRole('button', { name: 'Generalises 2 recorded' }).click();
    await expect(lead.getByRole('group', { name: 'Recorded core memories it generalises' })).toContainText('Prefers short answers when on the phone');
    await expect(page.getByRole('button', { name: /Read where it came from/ })).toHaveCount(0);

    const g1 = phone.memory('g1');
    const kind = lead.getByRole('combobox', { name: /^Kind of/ });
    const scope = lead.getByRole('combobox', { name: /^Where .* applies$/ });
    const initial = g1.updated_at;
    await kind.selectOption('instruction');
    await expect(kind).toHaveValue('instruction');
    expect(phone.saves).toEqual([{ id: 'g1', kind: 'instruction', version: initial }]);
    const changed = g1.updated_at;
    await scope.click();
    await expect(page.getByRole('listbox').getByRole('option')).toHaveText(['Every project', 'board-only', 'orchard-web']);
    await page.getByRole('listbox').getByRole('option', { name: 'board-only', exact: true }).click();
    await expect(scope).toHaveText('board-only');
    expect(phone.saves.at(-1)).toEqual({ id: 'g1', scope: 'board-only', version: changed });
    const opened = g1.updated_at;
    await lead.getByRole('button', { name: 'Edit' }).click();
    await lead.getByRole('textbox', { name: 'Core memory text' }).fill('Lead with the result, then why');
    await lead.getByRole('button', { name: /^Save/ }).click();
    await expect(page.getByRole('listitem', { name: 'Lead with the result, then why' })).toBeVisible();
    expect(phone.saves.at(-1)).toEqual({ id: 'g1', text: 'Lead with the result, then why', version: opened });

    await page.getByRole('button', { name: 'Write a guideline' }).first().click();
    const dialog = page.getByRole('dialog', { name: 'Write a guideline' });
    await dialog.getByRole('combobox', { name: 'Kind of the new guideline' }).selectOption('fact');
    await dialog.getByRole('combobox', { name: 'Where the new guideline applies' }).click();
    await page.getByRole('listbox').getByRole('option', { name: 'orchard-web', exact: true }).click();
    await expect(dialog.getByRole('combobox', { name: 'Where the new guideline applies' })).toHaveText('orchard-web');
    await dialog.getByRole('textbox', { name: 'New guideline' }).fill('Our tools run on Linux');
    expect(await small(page)).toEqual([]);
    await dialog.getByRole('button', { name: 'Add guideline' }).click();
    await expect(dialog).toBeHidden();
    await expect(page.getByRole('tab', { name: 'Guidelines, 5', selected: true })).toBeVisible();
    await expect(page.getByRole('listitem', { name: 'Our tools run on Linux' })).toBeVisible();
    expect(phone.saves.at(-1)).toEqual({ text: 'Our tools run on Linux', kind: 'fact', scope: 'orchard-web', covers: [] });
    expect(new URL(page.url()).hash).toBe('');
    expect(await small(page)).toEqual([]);
    expect(phone.writes).toEqual([]);
    expect(phone.laptop).toEqual([]);
  });

  test('approve a selection, undo in the toast, reject with the keyboard and undo with z', async ({ page }) => {
    const phone = await open(page);
    await coreMemories(page);
    await page.getByRole('tab', { name: 'Proposed, 1' }).click();
    const proposal = page.getByRole('listitem', { name: phone.memory('p1').text });
    const version = phone.memory('p1').updated_at;
    await proposal.getByRole('checkbox').click();
    const bulk = page.getByRole('toolbar', { name: 'Selected rows' });
    await expect(bulk.getByRole('button', { name: 'Reject 1' })).toBeEnabled();
    expect(await small(page)).toEqual([]);
    await bulk.getByRole('button', { name: 'Approve 1' }).click();
    await expect.poll(() => phone.saves).toEqual([{ id: 'p1', state: 'active', version }]);
    await expect(page.getByRole('tab', { name: 'Guidelines, 5' })).toBeVisible();
    const undo = page.getByRole('button', { name: 'Undo', exact: true });
    await expect(undo).toBeVisible();
    expect(await small(page)).toEqual([]);
    await undo.click();
    await expect.poll(() => phone.saves.at(-1)).toEqual({ id: 'p1', state: 'proposed' });
    await proposal.focus();
    await page.keyboard.press('r');
    await expect.poll(() => phone.saves.at(-1)).toEqual({ id: 'p1', state: 'retired' });
    await expect(page.getByRole('tab', { name: 'Retired, 2' })).toBeVisible();
    await page.keyboard.press('z');
    await expect.poll(() => phone.saves.at(-1)).toEqual({ id: 'p1', state: 'proposed' });
    await expect(proposal).toBeVisible();
    expect(phone.laptop).toEqual([]);
  });

  test('a stale approval returns the changed row and the reason, then Retry approves the new version', async ({ page }) => {
    const phone = await open(page);
    await coreMemories(page);
    await page.getByRole('tab', { name: 'Proposed, 1' }).click();
    const proposal = phone.memory('p1');
    const row = page.getByRole('list', { name: 'Proposed guidelines' }).getByRole('listitem');
    await expect(row).toHaveAttribute('aria-label', proposal.text);
    const version = proposal.updated_at;
    Object.assign(proposal, { text: 'Keep release notes under 300 words', updated_at: ++clock });
    await row.getByRole('button', { name: 'Approve' }).click();
    await expect(row).toHaveAttribute('aria-label', proposal.text);
    await expect(row.getByRole('alert')).toContainText('It changed after it was shown');
    expect(proposal.state).toBe('proposed');
    expect(phone.saves).toEqual([{ id: 'p1', state: 'active', version }]);
    const revised = proposal.updated_at;
    await row.getByRole('button', { name: 'Retry' }).click();
    await expect.poll(() => phone.saves.at(-1)).toEqual({ id: 'p1', state: 'active', version: revised });
    await expect(page.getByRole('tab', { name: 'Guidelines, 5' })).toBeVisible();
    expect(proposal.state).toBe('active');
    expect(phone.laptop).toEqual([]);
  });

  test('retire a guideline and restore it at the version shown', async ({ page }) => {
    const phone = await open(page);
    await coreMemories(page);
    await page.getByRole('tab', { name: 'Guidelines, 4' }).click();
    const guideline = phone.memory('g2');
    const row = page.getByRole('listitem', { name: guideline.text });
    await row.getByRole('button', { name: 'Retire' }).click();
    await expect.poll(() => phone.saves).toEqual([{ id: 'g2', state: 'retired' }]);
    await expect.poll(phone.reads).toBe(2);
    const version = guideline.updated_at;
    await page.getByRole('tab', { name: 'Retired, 2' }).click();
    await row.focus();
    await page.keyboard.press('a');
    await expect.poll(() => phone.saves.at(-1)).toEqual({ id: 'g2', state: 'active', version });
    await expect(page.getByRole('tab', { name: 'Retired, 1' })).toBeVisible();
    expect(phone.laptop).toEqual([]);
  });

  test('all three choices for recorded conflicts work and undo reopens them', async ({ page }) => {
    const phone = await open(page);
    await coreMemories(page);
    const row = page.getByRole('listitem', { name: phone.memory('r4').text });
    await expect(row.getByRole('group', { name: 'Earlier' })).toContainText(phone.memory('r5').text);
    expect(await small(page)).toEqual([]);
    for (const keep of ['newer', 'older', 'both']) {
      if (keep === 'both') {
        await row.focus();
        await page.keyboard.press('b');
      } else {
        await row.getByRole('button', { name: keep === 'newer' ? 'Use the newer' : 'Keep the earlier' }).click();
      }
      await expect.poll(() => phone.resolutions.at(-1)).toEqual({ id: 'r4', keep });
      await expect(row).toHaveCount(0);
      await expect(page.getByRole('tab', { name: keep === 'both' ? 'Retired, 1' : 'Retired, 2' })).toBeVisible();
      await page.keyboard.press('z');
      await expect.poll(() => phone.resolutions.at(-1)).toEqual({ id: 'r4', keep: 'open' });
      await expect(row).toBeVisible();
      await expect(page.getByRole('tab', { name: 'Recorded, 5' })).toBeVisible();
      await expect(page.getByRole('tab', { name: 'Retired, 1' })).toBeVisible();
    }
    expect(phone.laptop).toEqual([]);
  });

  test('overwrite a guideline, undo to restore it, then leave it as is', async ({ page }) => {
    const phone = await open(page);
    await coreMemories(page);
    const rewrite = page.getByRole('listitem', { name: phone.memory('p2').text });
    const version = phone.memory('p2').updated_at;
    await rewrite.getByRole('button', { name: 'Overwrite' }).click();
    await expect.poll(() => phone.saves).toEqual([{ id: 'p2', state: 'active', version }]);
    await expect(page.getByRole('tab', { name: 'Retired, 2' })).toBeVisible();
    await page.keyboard.press('z');
    await expect.poll(() => phone.saves.at(-1)).toEqual({ id: 'p2', state: 'proposed' });
    await expect(page.getByRole('tab', { name: 'Retired, 1' })).toBeVisible();
    await rewrite.getByRole('button', { name: 'Leave as is' }).click();
    await expect.poll(() => phone.saves.at(-1)).toEqual({ id: 'p2', state: 'retired' });
    await expect(page.getByRole('tab', { name: 'Conflicts, 1' })).toBeVisible();
    expect(phone.memory('g4').state).toBe('active');
    expect(phone.laptop).toEqual([]);
  });

  test('make guidelines from one record and from a selection', async ({ page }) => {
    const phone = await open(page);
    await coreMemories(page);
    await page.getByRole('tab', { name: 'Recorded, 5' }).click();
    const first = page.getByRole('listitem', { name: phone.memory('r3').text });
    const second = page.getByRole('listitem', { name: phone.memory('r2').text });
    const dialog = page.getByRole('dialog', { name: 'Make a guideline' });
    const text = dialog.getByRole('textbox', { name: 'New guideline' });
    await first.getByRole('button', { name: 'Make a guideline' }).click();
    await expect(text).toHaveValue(phone.memory('r3').text);
    await text.fill('Trim the changelog');
    await dialog.getByRole('button', { name: 'Add guideline' }).click();
    await expect(first).toContainText('In a guideline');
    expect(phone.saves.at(-1)).toMatchObject({ text: 'Trim the changelog', covers: ['r3'] });
    await first.getByRole('checkbox').click();
    await second.getByRole('checkbox').click();
    await page.getByRole('toolbar', { name: 'Selected rows' }).getByRole('button', { name: 'Make a guideline from 2' }).click();
    await expect(dialog.getByRole('group')).toContainText(phone.memory('r2').text);
    await text.fill('Use short sentences');
    await dialog.getByRole('button', { name: 'Add guideline' }).click();
    await expect(dialog).toBeHidden();
    expect(phone.saves.at(-1)).toMatchObject({ text: 'Use short sentences', covers: ['r3', 'r2'] });
    await second.focus();
    await page.keyboard.press('g');
    await expect(text).toHaveValue(phone.memory('r2').text);
    expect(phone.laptop).toEqual([]);
  });

  test('leaving sends queued approvals and settlements with keepalive', async ({ page }) => {
    await page.addInitScript(() => {
      const sent: string[] = [], { fetch } = window;
      Object.assign(window, { sent });
      window.fetch = (input, init) => {
        if (init?.keepalive) sent.push(String(input));
        return fetch(input, init);
      };
    });
    const phone = await open(page);
    await coreMemories(page);
    // Hold the first decision in flight so the next two wait in the queue.
    let release!: () => void;
    const held = new Promise<void>(resolve => { release = resolve; });
    await page.route('**/api/satellite/change/save-core', async route => {
      await held;
      await route.fallback();
    }, { times: 1 });
    try {
      const first = page.waitForRequest('**/api/satellite/change/save-core');
      await page.getByRole('button', { name: 'Leave as is' }).click();
      await first;
      await page.getByRole('button', { name: 'Keep both' }).click();
      await page.getByRole('tab', { name: 'Proposed, 1' }).click();
      const version = phone.memory('p1').updated_at;
      await page.getByRole('button', { name: 'Approve', exact: true }).click();
      expect(phone.saves).toEqual([]);
      expect(phone.resolutions).toEqual([]);
      await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pagehide')));
      await expect.poll(() => phone.resolutions).toEqual([{ id: 'r4', keep: 'both' }]);
      await expect.poll(() => phone.saves).toEqual([{ id: 'p1', version, state: 'active' }]);
      expect(await page.evaluate(() => (window as unknown as { sent: string[] }).sent)).toEqual([
        '/api/satellite/change/resolve-core', '/api/satellite/change/save-core',
      ]);
    } finally { release(); }
    await expect.poll(() => phone.saves.at(-1)).toEqual({ id: 'p2', state: 'retired' });
    expect(phone.laptop).toEqual([]);
  });

  test('a finished exchange reads the core memories again once no text is being edited, and a stale edit is refused and keeps the draft', async ({ page }) => {
    const phone = await open(page);
    await coreMemories(page);
    await page.getByRole('tab', { name: 'Guidelines, 4' }).click();
    const commit = page.getByRole('listitem', { name: 'Commit only when I ask' });
    await commit.getByRole('button', { name: 'Edit' }).click();
    await commit.getByRole('textbox', { name: 'Core memory text' }).fill('Commit when I say so');
    // The laptop changed the same guideline, and an exchange brought it here while the editor is open.
    const read = phone.reads();
    const g2 = phone.store.find(m => m.id === 'g2')!;
    const opened = g2.updated_at;
    Object.assign(g2, { text: 'Commit only when I ask, and never amend', updated_at: opened + 5 });
    phone.views.core = view(phone.store);
    phone.views.status = STATUS(now);
    await page.waitForTimeout(2600);  // past the status poll
    expect(phone.reads()).toBe(read);
    await expect(commit.getByRole('textbox', { name: 'Core memory text' })).toHaveValue('Commit when I say so');
    // Saved at the version it opened at, the edit is refused. The editor stays open with the draft, and
    // the page reads what the laptop wrote and shows it above the draft.
    await commit.getByRole('button', { name: /^Save/ }).click();
    await expect(page.getByText('It changed after it was shown: read it again before you decide')).toBeVisible();
    expect(phone.saves).toEqual([{ id: 'g2', text: 'Commit when I say so', version: opened }]);
    const newer = page.getByRole('listitem', { name: 'Commit only when I ask, and never amend' });
    await expect(newer.getByRole('textbox', { name: 'Core memory text' })).toHaveValue('Commit when I say so');
    await expect(newer.getByRole('status')).toContainText('It now reads: Commit only when I ask, and never amend');
    expect(phone.reads()).toBe(read + 1);
    // Saved again, at the version now shown, the draft takes its place and the editor closes.
    await newer.getByRole('button', { name: /^Save/ }).click();
    await expect(page.getByRole('listitem', { name: 'Commit when I say so' })).toBeVisible();
    await expect(page.getByRole('textbox', { name: 'Core memory text' })).toHaveCount(0);
    expect(phone.saves).toEqual([{ id: 'g2', text: 'Commit when I say so', version: opened },
      { id: 'g2', text: 'Commit when I say so', version: opened + 5 }]);
    expect(phone.reads()).toBe(read + 2);
    // With no editor open, the next exchange is read at once.
    Object.assign(g2, { text: 'Commit when I ask', updated_at: g2.updated_at + 9 });
    phone.views.core = view(phone.store);
    phone.views.status = STATUS(now + 60);
    await expect(page.getByRole('listitem', { name: 'Commit when I ask' })).toBeVisible();
    expect(phone.reads()).toBe(read + 3);
    expect(phone.laptop).toEqual([]);
  });
});

test.describe('on a portrait tablet', () => {
  test.use({ viewport: { width: 900, height: 1500 }, hasTouch: true });

  test('the desktop page fits the width with 44 px targets', async ({ page }) => {
    const phone = await open(page);
    await coreMemories(page);
    await expect(page.getByRole('tab', { name: 'Conflicts, 2', selected: true })).toBeVisible();
    expect(await small(page)).toEqual([]);
    await page.getByRole('button', { name: 'Keep both' }).click();
    await expect.poll(() => phone.resolutions).toEqual([{ id: 'r4', keep: 'both' }]);
    await page.getByRole('tab', { name: 'Guidelines, 4' }).click();
    await expect(page.getByRole('listitem', { name: 'Use pnpm in this repository' })
      .getByRole('combobox', { name: /^Where .* applies$/ })).toHaveText('orchard-web');
    expect(await small(page)).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(900);
    expect(phone.laptop).toEqual([]);
  });

  test('at 768 px the recorded text has room above the controls and a tap beside the box selects it', async ({ page }) => {
    await page.setViewportSize({ width: 768, height: 1024 });
    const phone = await open(page);
    await coreMemories(page);
    await page.getByRole('tab', { name: 'Recorded, 5' }).click();
    const row = page.getByRole('listitem', { name: phone.memory('r4').text });
    const text = await row.getByText(phone.memory('r4').text, { exact: true }).boundingBox();
    const kind = await row.getByRole('combobox', { name: /^Kind/ }).boundingBox();
    expect(text!.width).toBeGreaterThan(450);
    expect(kind!.y).toBeGreaterThan(text!.y + text!.height);
    expect(await small(page)).toEqual([]);
    const check = await row.getByRole('checkbox').boundingBox();
    await page.touchscreen.tap(check!.x + check!.width / 2 - 20, check!.y + check!.height / 2);
    await expect(page.getByRole('toolbar', { name: 'Selected rows' })).toContainText('1 selected');
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(768);
    expect(phone.laptop).toEqual([]);
  });
});

test.describe('on a phone', () => {
  test.use({ viewport: { width: 412, height: 915 }, hasTouch: true });

  test('Core memories keeps today\'s list, edits a core memory\'s text at its version and writes a new one', async ({ page }) => {
    const phone = await open(page);
    await coreMemories(page);
    await expect(page.getByRole('tablist')).toHaveCount(0);
    const items = page.locator('#satellite-page').getByRole('button', { name: /Commit only when I ask/ });
    await expect(items).toContainText('instruction · * · active');
    await expect(page.getByRole('button', { name: /Always write documentation in British English/ })).toContainText('retired');
    const g2 = phone.store.find(m => m.id === 'g2')!.updated_at;
    await items.click();
    await page.getByRole('textbox', { name: 'Core memory' }).fill('Commit when I say so');
    await page.getByRole('button', { name: 'Save changes' }).click();
    await expect(page.getByRole('button', { name: /Commit when I say so/ })).toBeVisible();
    await page.getByRole('button', { name: 'New preference' }).click();
    await page.getByRole('textbox', { name: 'Core memory' }).fill('Name files in lower case');
    await page.getByRole('button', { name: 'Save preference' }).click();
    await expect(page.getByRole('button', { name: /Name files in lower case/ })).toBeVisible();
    expect(phone.saves).toEqual([{ id: 'g2', version: g2, text: 'Commit when I say so' }, { text: 'Name files in lower case' }]);
    expect(await small(page)).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(412);
    expect(phone.laptop).toEqual([]);
  });

  test('a stale edit is refused and keeps the draft', async ({ page }) => {
    const phone = await open(page);
    await coreMemories(page);
    const g2 = phone.store.find(m => m.id === 'g2')!;
    const opened = g2.updated_at;
    await page.locator('#satellite-page').getByRole('button', { name: /Commit only when I ask/ }).click();
    await page.getByRole('textbox', { name: 'Core memory' }).fill('Commit when I say so');
    // The laptop changed the same core memory, and an exchange brought it to the phone's store.
    Object.assign(g2, { text: 'Commit only when I ask, and never amend', updated_at: opened + 5 });
    await page.getByRole('button', { name: 'Save changes' }).click();
    await expect(page.getByText('It changed after it was shown: read it again before you decide')).toBeVisible();
    await expect(page.getByRole('textbox', { name: 'Core memory' })).toHaveValue('Commit when I say so');
    expect(phone.saves).toEqual([{ id: 'g2', version: opened, text: 'Commit when I say so' }]);
    expect(phone.laptop).toEqual([]);
  });
});
