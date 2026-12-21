import { expect, test, type Page } from '@playwright/test';
import { ID, NOW, STATUS, openPhone, skillsPage, skillsView } from './satellite-skills-fixtures';

// Ranyar's Skills and personas (T-n75c2): from 768 px the desktop's Skills page
// on the phone's synced skills and personas, through the data seam (ADR 0554).
// On a landscape tablet the list sits beside the open one; in portrait the list
// is the page and an item opens as a page with Back. The phone writes a new one
// and edits an item's instructions at the version it showed, as it did before;
// what only the laptop changes is shown disabled, and the page says so. A phone
// keeps today's list. Nothing asks a laptop's /api.

/** Buttons, selects and tabs smaller than the frame's 44 px, in the page or in `root`. */
const small = (page: Page, root = page.locator('#satellite-page')) => root.locator('button, select, [role=tab]').evaluateAll(elements =>
  elements.flatMap(element => {
    const box = element.getBoundingClientRect();
    if (!box.width || !box.height) return [];
    return box.width < 43.5 || box.height < 43.5 ? [`${element.tagName} "${(element.getAttribute('aria-label') || element.textContent || '').trim().slice(0, 30)}"`] : [];
  }));

const list = (page: Page) => page.getByRole('navigation', { name: 'Skills and personas' });
const back = (page: Page) => page.getByRole('button', { name: 'All skills and personas' });
const instructions = (page: Page) => page.getByRole('textbox', { name: 'SKILL.md' });

test.describe('on a landscape tablet', () => {
  test.use({ viewport: { width: 1500, height: 900 }, hasTouch: true });

  test('the desktop list sits beside the open one, the laptop\'s changes disabled, and the phone\'s writes work', async ({ page }) => {
    const phone = await openPhone(page);
    await skillsPage(page);
    // The frame's one header, with the desktop's count and actions; the clients' folders are the laptop's.
    await expect(page.getByRole('heading', { name: 'Skills and personas 6', level: 1 })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Refresh' })).toHaveCount(0);
    await expect(page.getByRole('note')).toContainText('Here you can write a skill or persona and edit its instructions.');
    await expect(page.getByRole('note')).toContainText('change on your laptop');
    for (const group of ['Skills', 'Personas', 'Built-in skills', 'Removed']) await expect(list(page).getByText(group, { exact: true })).toBeVisible();
    await expect(list(page).getByText('In your clients')).toHaveCount(0);
    await expect(list(page).getByRole('button', { name: /^plan-a-trip off$/ })).toBeVisible();
    await expect(page.getByText('On this device', { exact: true })).toBeVisible();

    // The open one shows beside the list, with no Back.
    await list(page).getByRole('button', { name: 'cut-a-release' }).click();
    await expect(page.getByText('Cut a release: bump the version, tag it and write the notes.', { exact: true })).toBeVisible();
    await expect(list(page)).toBeVisible();
    await expect(back(page)).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'cut-a-release', pressed: true })).toBeVisible();
    for (const name of ['Disable', 'Remove']) await expect(page.getByRole('button', { name })).toBeDisabled();
    await page.getByRole('button', { name: 'Remove' }).click({ force: true });
    await expect(page.getByRole('button', { name: 'Remove' })).toHaveAttribute('title', 'Changes on your laptop');
    // Earlier versions show; restoring one is the laptop's.
    await expect(page.getByText('Earlier versions', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Restore' })).toBeDisabled();
    // Its other files are read-only; its instructions save at the version shown.
    await page.getByRole('tab', { name: 'scripts/tag.sh' }).click();
    await expect(page.getByRole('textbox', { name: 'scripts/tag.sh' })).toHaveAttribute('readonly', '');
    await page.getByRole('tab', { name: 'SKILL.md' }).click();
    const text = await instructions(page).inputValue();
    await instructions(page).fill(text.replace('write the release notes', 'write the notes for people'));
    await page.getByRole('button', { name: 'Save' }).click();
    await expect(page.getByText('Saved cut-a-release')).toBeVisible();
    expect(phone.saves).toEqual([{ id: ID.release, hash: `h-${ID.release.slice(0, 4)}-1`,
      files: { 'SKILL.md': text.replace('write the release notes', 'write the notes for people'), 'scripts/tag.sh': 'git tag -s "v$1" -m "Release $1"\n' } }]);
    await expect(instructions(page)).toHaveValue(/write the notes for people/);
    await expect(page.getByRole('button', { name: 'Save' })).toBeDisabled();

    // A built-in reads only; forking it is the laptop's.
    await list(page).getByRole('button', { name: 'board-tasks' }).click();
    await expect(page.getByText('Ships with this Istaryo release, read-only')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Fork', exact: true })).toBeDisabled();
    await expect(instructions(page)).toHaveAttribute('readonly', '');
    await expect(page.getByRole('button', { name: 'Save' })).toHaveCount(0);
    // A forked built-in opens its fork; the fork shows how the release changed, and resetting is the laptop's.
    await list(page).getByRole('button', { name: /^memory-first forked/ }).click();
    await page.getByRole('button', { name: 'Open your fork' }).click();
    await expect(page.getByText('Fork of the built-in skill')).toBeVisible();
    await expect(page.getByLabel('Difference between your fork of memory-first and the built-in')).toContainText('+Search first.');
    for (const button of await page.getByRole('button', { name: 'Reset to built-in' }).all()) await expect(button).toBeDisabled();

    // A new persona, written as the phone did, opens beside the list.
    await page.getByRole('button', { name: 'New persona' }).click();
    const dialog = page.getByRole('dialog', { name: 'New persona' });
    // Measured once it has zoomed in to its size.
    await dialog.evaluate(element => Promise.all(element.getAnimations({ subtree: true }).map(animation => animation.finished)));
    expect(await small(page, dialog)).toEqual([]);
    await dialog.getByLabel('Name').fill('Trip Planner');
    await dialog.getByLabel('Description').fill('Plans trips by train.');
    await dialog.getByLabel('Its prompt').fill('Find the train first.');
    await dialog.getByRole('button', { name: 'Add persona' }).click();
    await expect(dialog).toBeHidden();
    expect(phone.saves.at(-1)).toEqual({ kind: 'persona', name: 'trip-planner', description: 'Plans trips by train.', text: 'Find the train first.' });
    await expect(list(page).getByRole('button', { name: 'trip-planner', pressed: true })).toBeVisible();
    await expect(page.getByText('Plans trips by train.', { exact: true })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Skills and personas 7', level: 1 })).toBeVisible();

    expect(await small(page)).toEqual([]);
    expect(phone.writes.map(([name]) => name)).toEqual([]);  // every write went through save-skill above
    expect(phone.laptop).toEqual([]);
  });

  test('a finished exchange reads them again once no file is being edited, and a refused edit keeps its draft until reverted', async ({ page }) => {
    const phone = await openPhone(page);
    await skillsPage(page);
    await list(page).getByRole('button', { name: 'code-reviewer' }).click();
    const persona = page.getByRole('textbox', { name: 'PERSONA.md' });
    await expect(persona).toHaveValue(/You review diffs/);
    await persona.fill(`${await persona.inputValue()}Name the line.\n`);
    // The laptop changed the same persona, and an exchange brought it here while the draft is open.
    const read = phone.reads();
    const held = phone.store.find(i => i.id === ID.reviewer)!;
    const opened = held.hash;
    held.files = { 'PERSONA.md': held.files['PERSONA.md'].replace('You review diffs', 'You review every diff') };
    held.hash = `${opened}-laptop`;
    phone.views.skills = skillsView(phone.store);
    phone.views.status = STATUS(NOW);
    await page.waitForTimeout(2600);  // past the status poll
    expect(phone.reads()).toBe(read);
    await expect(persona).toHaveValue(/Name the line/);
    // Saved at the version it opened at, the edit is refused and the draft stays.
    await page.getByRole('button', { name: 'Save' }).click();
    await expect(page.getByText('This item is read-only or has changed. Open it again.')).toBeVisible();
    expect(phone.saves.map(save => save.hash)).toEqual([opened]);
    await expect(persona).toHaveValue(/Name the line/);
    expect(phone.reads()).toBe(read);
    // Revert reads the newer copy, which the editor then shows.
    await page.getByRole('button', { name: 'Revert' }).click();
    await expect(persona).toHaveValue(/You review every diff/);
    expect(phone.reads()).toBe(read + 1);
    // With no draft open, the next exchange is read at once.
    held.description = 'Reviews a diff before it is committed.';
    phone.views.skills = skillsView(phone.store);
    phone.views.status = STATUS(NOW + 60);
    await expect(page.getByText('Reviews a diff before it is committed.', { exact: true })).toBeVisible();
    expect(phone.reads()).toBe(read + 2);
    expect(phone.laptop).toEqual([]);
  });
});

test.describe('on a tablet that turns', () => {
  test.use({ viewport: { width: 1500, height: 900 }, hasTouch: true });

  test('an unsaved edit stays open across the turn both ways, and saves at the version it was shown at', async ({ page }) => {
    const phone = await openPhone(page);
    await skillsPage(page);
    await list(page).getByRole('button', { name: 'cut-a-release' }).click();
    const text = await instructions(page).inputValue();
    const tag = 'git tag -s "v$1" -m "Release $1"\n';
    // Typed in landscape, turned to portrait: the draft stays, with the keyboard's focus, and Save saves it.
    const portrait = text.replace('write the release notes', 'write the notes, typed in landscape');
    await instructions(page).fill(portrait);
    await page.setViewportSize({ width: 900, height: 1500 });
    await expect(back(page)).toBeVisible();
    await expect(list(page)).toHaveCount(0);
    await expect(instructions(page)).toHaveValue(portrait);
    await expect(instructions(page)).toBeFocused();
    await page.getByRole('button', { name: 'Save' }).click();
    await expect(page.getByText('Saved cut-a-release')).toBeVisible();
    // Typed in portrait, turned back to landscape: the same.
    const landscape = portrait.replace('typed in landscape', 'typed in portrait');
    await instructions(page).fill(landscape);
    await page.setViewportSize({ width: 1500, height: 900 });
    await expect(list(page)).toBeVisible();
    await expect(back(page)).toHaveCount(0);
    await expect(instructions(page)).toHaveValue(landscape);
    await expect(instructions(page)).toBeFocused();
    await page.getByRole('button', { name: 'Save' }).click();
    await expect(page.getByText('Saved cut-a-release')).toHaveCount(2);
    const first = `h-${ID.release.slice(0, 4)}-1`;
    expect(phone.saves).toEqual([
      { id: ID.release, hash: first, files: { 'SKILL.md': portrait, 'scripts/tag.sh': tag } },
      { id: ID.release, hash: `${first}-2`, files: { 'SKILL.md': landscape, 'scripts/tag.sh': tag } },
    ]);
    await expect(instructions(page)).toHaveValue(landscape);
    expect(phone.laptop).toEqual([]);
  });
});

test.describe('on a portrait tablet', () => {
  test.use({ viewport: { width: 900, height: 1500 }, hasTouch: true });

  test('the desktop list is the page, an item opens as a page with Back, and Back returns to the list', async ({ page }) => {
    const phone = await openPhone(page);
    await skillsPage(page);
    await expect(list(page).getByRole('button', { name: 'cut-a-release' })).toBeVisible();
    await expect(back(page)).toHaveCount(0);
    expect(await small(page)).toEqual([]);

    await list(page).getByRole('button', { name: 'release-writer' }).click();
    await expect(back(page)).toBeFocused();
    await expect(list(page)).toHaveCount(0);
    await expect(page.getByText('Writes release notes people read.', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Disable' })).toBeDisabled();
    // The instructions save here too.
    const persona = page.getByRole('textbox', { name: 'PERSONA.md' });
    await persona.fill(`${await persona.inputValue()}Keep it short.\n`);
    await page.getByRole('button', { name: 'Save' }).click();
    await expect(page.getByText('Saved release-writer')).toBeVisible();
    expect(phone.saves).toHaveLength(1);
    expect(await small(page)).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(900);

    await back(page).click();
    await expect(list(page)).toBeVisible();
    await expect(list(page).getByRole('button', { name: 'release-writer' })).toBeFocused();
    await expect(page.getByText('Writes release notes people read.', { exact: true })).toHaveCount(0);
    // A new skill opens as a page too.
    await page.getByRole('button', { name: 'New skill' }).click();
    const dialog = page.getByRole('dialog', { name: 'New skill' });
    await dialog.getByLabel('Name').fill('pack-for-a-trip');
    await dialog.getByLabel('Description').fill('Pack light.');
    await dialog.getByLabel('Instructions').fill('One bag.');
    await dialog.getByRole('button', { name: 'Add skill' }).click();
    await expect(back(page)).toBeVisible();
    await expect(page.getByText('Pack light.', { exact: true })).toBeVisible();
    expect(phone.laptop).toEqual([]);
  });
});

test.describe('on a phone', () => {
  test.use({ viewport: { width: 412, height: 915 }, hasTouch: true });

  test('Skills and personas keeps today\'s list, opens an item as a page with Back, edits its instructions and writes a new one', async ({ page }) => {
    const phone = await openPhone(page);
    await skillsPage(page);
    await expect(list(page)).toHaveCount(0);
    const item = page.locator('#satellite-page').getByRole('button', { name: /cut-a-release/ });
    await expect(item).toContainText('skill · active');
    await expect(page.locator('#satellite-page').getByRole('button', { name: /plan-a-trip/ })).toContainText('skill · disabled');
    await item.click();
    await expect(page.getByRole('heading', { name: 'cut-a-release', level: 2 })).toBeVisible();
    await expect(page.getByText('scripts/tag.sh')).toBeVisible();
    const textbox = page.getByRole('textbox', { name: 'Instructions' });
    const text = await textbox.inputValue();
    await textbox.fill(text.replace('write the release notes', 'write the notes'));
    await page.getByRole('button', { name: 'Save changes' }).click();
    await expect(item).toBeVisible();
    expect(phone.saves).toEqual([{ id: ID.release, hash: `h-${ID.release.slice(0, 4)}-1`,
      files: { 'SKILL.md': text.replace('write the release notes', 'write the notes'), 'scripts/tag.sh': 'git tag -s "v$1" -m "Release $1"\n' } }]);
    // Back returns to the list without saving.
    await page.locator('#satellite-page').getByRole('button', { name: /code-reviewer/ }).click();
    await page.getByRole('button', { name: '← Back' }).click();
    await expect(item).toBeVisible();
    expect(phone.saves).toHaveLength(1);
    await page.getByRole('button', { name: 'New skill or persona' }).click();
    await page.getByRole('combobox', { name: 'Kind' }).selectOption('persona');
    await page.getByRole('textbox', { name: 'Name' }).fill('packer');
    await page.getByRole('textbox', { name: 'Description' }).fill('Packs light');
    await page.getByRole('textbox', { name: 'Instructions' }).fill('One bag.');
    await page.getByRole('button', { name: 'Save instructions' }).click();
    await expect(page.locator('#satellite-page').getByRole('button', { name: /packer/ })).toContainText('persona · active');
    expect(phone.saves.at(-1)).toEqual({ kind: 'persona', name: 'packer', description: 'Packs light', text: 'One bag.' });
    expect(phone.laptop).toEqual([]);
  });
});
