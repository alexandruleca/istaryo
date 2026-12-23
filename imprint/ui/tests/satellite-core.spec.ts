import { expect, test, type Page } from '@playwright/test';
import { fakePhone } from './phone-fixtures';

// Ranyar's Core memories (T-k8fzr): from 768 px the desktop's Core memories
// page on the phone's synced core memories, through the data seam (ADR 0556).
// The phone writes a guideline's text and edits a core memory's text, as it
// did before; what only the laptop changes is shown disabled, and the page
// says so. A phone keeps today's list. Nothing asks a laptop's /api.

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
  return { memories: list, budget: 3000, used, kinds: ['preference', 'instruction', 'fact'], max_text: 600 };
}

const STATUS = (last: number) => ({ pairs: [{ name: 'Studio PC', workspace: 'team', last, error: '', active: false }], pairing: {}, push: null });

/** Ranyar unlocked on a fake phone whose change/save-core writes to its core memories as satellite_http.save_core
 * does: a new guideline, or a text edit refused once the version it names is no longer the one held. */
async function open(page: Page) {
  const store = memories();
  const views: Record<string, unknown> = { status: STATUS(now - 120), live: [], needs: [], core: view(store) };
  const phone = await fakePhone(page, views);
  const saves: Record<string, unknown>[] = [];
  await page.route('**/api/satellite/change/save-core', async route => {
    const body = route.request().postDataJSON();
    saves.push(body);
    const held = store.find(m => m.id === body.id);
    if (body.id && held?.updated_at !== body.version) {
      return route.fulfill({ status: 400, json: { error: 'It changed after it was shown: read it again before you decide' } });
    }
    clock += 60;
    const saved = held ? Object.assign(held, { text: body.text, updated_at: clock })
      : core(`n${store.length}`, body.text, { origin: 'user' });
    if (!held) store.push(saved);
    views.core = view(store);
    await route.fulfill({ json: saved });
  });
  await page.goto('/satellite/#dashboard=unlock');
  const width = page.viewportSize()!.width;
  await expect(page.getByRole('heading', { name: width >= 768 ? 'Home' : 'Ranyar', level: 1 })).toBeVisible();
  const reads = () => phone.asked.filter(path => path === 'read/core').length;
  return { ...phone, views, store, saves, reads };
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

/** Buttons, selects and tabs smaller than the frame's 44 px. */
const small = (page: Page) => page.locator('#satellite-page').locator('button, select, [role=tab]').evaluateAll(elements =>
  elements.flatMap(element => {
    const box = element.getBoundingClientRect();
    if (!box.width || !box.height) return [];
    return box.width < 43.5 || box.height < 43.5 ? [`${element.tagName} "${(element.getAttribute('aria-label') || element.textContent || '').trim().slice(0, 30)}"`] : [];
  }));

test.describe('on a landscape tablet', () => {
  test.use({ viewport: { width: 1500, height: 900 }, hasTouch: true });

  test('the desktop page shows the phone\'s core memories, the laptop\'s decisions disabled, and saves text the phone could', async ({ page }) => {
    const phone = await open(page);
    await coreMemories(page);
    // The desktop's budget and tabs under the frame's one header, which holds Write a guideline.
    await expect(page.getByRole('heading', { level: 1 })).toHaveCount(1);
    await expect(page.getByRole('note')).toContainText('Here you can write a guideline and edit any core memory\'s text.');
    await expect(page.getByRole('note')).toContainText('change on your laptop');
    const used = tokens('Lead answers with the result, then the reasoning') + tokens('Commit only when I ask')
      + tokens('Run the whole test suite before every push');
    await expect(page.getByText(`${used} used by the guidelines for every project`)).toBeVisible();
    for (const [name, count] of [['Conflicts', 2], ['Guidelines', 4], ['Proposed', 1], ['Recorded', 5], ['Retired', 1]] as const) {
      await expect(page.getByRole('tab', { name: `${name}, ${count}` })).toBeVisible();
    }
    // Conflicts open first, as on the desktop; settling one is the laptop's.
    const conflicts = page.getByRole('list', { name: 'Conflicts to settle' });
    const tabs = conflicts.getByRole('listitem', { name: 'Wants tabs for indentation in Go code' });
    await expect(tabs.getByRole('group', { name: 'Earlier' })).toContainText('Wants spaces for indentation everywhere');
    for (const name of ['Use the newer', 'Keep the earlier', 'Keep both']) await expect(tabs.getByRole('button', { name })).toBeDisabled();
    await tabs.getByRole('button', { name: 'Use the newer' }).click({ force: true });
    await expect(page.getByText(/^Used the newer/)).toHaveCount(0);
    const rewrite = conflicts.getByRole('listitem', { name: /^Run the full test suite in CI/ });
    for (const name of ['Overwrite', 'Leave as is']) await expect(rewrite.getByRole('button', { name })).toBeDisabled();
    // A tablet's keyboard says where a decision is made, and decides nothing.
    await tabs.click();
    await page.keyboard.press('a');
    await expect(page.getByText('Changes on your laptop', { exact: true }).first()).toBeAttached();

    // Guidelines: the text edits, and kind, scope and Retire are read-only.
    await page.getByRole('tab', { name: 'Guidelines, 4' }).click();
    const lead = page.getByRole('listitem', { name: 'Lead answers with the result, then the reasoning' });
    await expect(lead.getByRole('combobox', { name: /^Kind of/ })).toBeDisabled();
    await expect(lead.getByRole('combobox', { name: /^Where .* applies$/ })).toBeDisabled();
    await expect(lead.getByRole('button', { name: 'Retire' })).toBeDisabled();
    // What a guideline generalises shows; the sources it came from are the laptop's.
    await lead.getByRole('button', { name: 'Generalises 2 recorded' }).click();
    await expect(lead.getByRole('group', { name: 'Recorded core memories it generalises' })).toContainText('Prefers short answers when on the phone');
    await expect(page.getByRole('button', { name: /Read where it came from/ })).toHaveCount(0);
    const g1 = phone.store.find(m => m.id === 'g1')!.updated_at;
    await lead.getByRole('button', { name: 'Edit' }).click();
    await lead.getByRole('textbox', { name: 'Core memory text' }).fill('Lead with the result, then why');
    await lead.getByRole('button', { name: /^Save/ }).click();
    await expect(page.getByRole('listitem', { name: 'Lead with the result, then why' })).toBeVisible();
    expect(phone.saves).toEqual([{ id: 'g1', text: 'Lead with the result, then why', version: g1 }]);

    // Proposed: approving and rejecting are the laptop's.
    await page.getByRole('tab', { name: 'Proposed, 1' }).click();
    const proposal = page.getByRole('listitem', { name: 'Keep release notes under 200 words' });
    await expect(proposal.getByRole('button', { name: 'Approve' })).toBeDisabled();
    await expect(proposal.getByRole('button', { name: 'Reject' })).toBeDisabled();
    await expect(proposal.getByRole('button', { name: 'Edit' })).toBeEnabled();
    // So are the selection's actions.
    await proposal.getByRole('checkbox').click();
    await expect(page.getByRole('toolbar', { name: 'Selected rows' }).getByRole('button', { name: 'Approve 1' })).toBeDisabled();
    await page.getByRole('toolbar', { name: 'Selected rows' }).getByRole('button', { name: /^Clear/ }).click();

    // Recorded: a record's text edits too, and making a guideline from it is the laptop's.
    await page.getByRole('tab', { name: 'Recorded, 5' }).click();
    const recorded = page.getByRole('listitem', { name: 'Trimmed the changelog to the essentials' });
    await expect(recorded.getByRole('button', { name: 'Make a guideline' })).toBeDisabled();
    await expect(recorded.getByRole('button', { name: 'Edit' })).toBeEnabled();

    // Write a guideline: the text, a preference for every project.
    await page.getByRole('button', { name: 'Write a guideline' }).first().click();
    const dialog = page.getByRole('dialog', { name: 'Write a guideline' });
    await expect(dialog.getByRole('combobox', { name: 'Kind of the new guideline' })).toBeDisabled();
    await expect(dialog.getByRole('combobox', { name: 'Where the new guideline applies' })).toHaveText('Every project');
    await expect(dialog).toContainText('Here a guideline is a preference for every project. Change that on your laptop.');
    await dialog.getByRole('textbox', { name: 'New guideline' }).fill('Name files in lower case');
    await dialog.getByRole('button', { name: 'Add guideline' }).click();
    await expect(dialog).toBeHidden();
    await expect(page.getByRole('tab', { name: 'Guidelines, 5', selected: true })).toBeVisible();
    await expect(page.getByRole('listitem', { name: 'Name files in lower case' })).toBeVisible();
    expect(phone.saves.at(-1)).toEqual({ text: 'Name files in lower case' });
    // The tab stays in the page: the shell's address is its own.
    expect(new URL(page.url()).hash).toBe('');
    expect(await small(page)).toEqual([]);
    expect(phone.writes.map(([name]) => name)).toEqual([]);  // every write went through save-core above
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
    await page.getByRole('tab', { name: 'Guidelines, 4' }).click();
    await expect(page.getByRole('listitem', { name: 'Use pnpm in this repository' })
      .getByRole('combobox', { name: /^Where .* applies$/ })).toHaveText('orchard-web');
    expect(await small(page)).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(900);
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
