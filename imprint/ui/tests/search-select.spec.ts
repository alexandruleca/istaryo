import { test, expect, type Page } from '@playwright/test';
import { NOTES, NotesApi, openNotes, stored } from './notes-fixtures';

// The searchable picker (components/ui/search-select.tsx) through the Notes
// list's project filter: a popover under the trigger with a mouse, a sheet at
// the top of the screen on a touch screen.

test.use({ locale: 'en-GB', timezoneId: 'Europe/Bucharest' });

/** Notes in five projects, one of them with accents. */
const notes = () => [
  ...NOTES(),
  stored({ id: 'evening', title: 'Evening classes', project: 'École du soir' }),
  stored({ id: 'map', title: 'Map of the north', project: 'atlas' }),
];
const trigger = (page: Page) => page.getByRole('combobox', { name: 'Show a project' });
const search = (page: Page) => page.getByRole('combobox', { name: 'Find a project' });
const options = (page: Page) => page.getByRole('listbox').getByRole('option');
const list = (page: Page) => page.getByRole('navigation', { name: 'Notes', exact: true });

test('typing narrows the projects, ignoring case and accents, and the pinned All stays', async ({ page }) => {
  await openNotes(page, new NotesApi(notes()));
  await expect(trigger(page)).toHaveText('All projects');
  await trigger(page).click();
  await expect(search(page)).toBeFocused();
  await expect(options(page)).toHaveText(['All projects', 'atlas 1', 'bookworm 1', 'École du soir 1', 'notes 2', 'woodshop 1']);
  await expect(page.getByRole('option', { name: 'All projects' })).toHaveAttribute('aria-selected', 'true');

  await search(page).fill('ECOLE');
  await expect(options(page)).toHaveText(['All projects', 'École du soir 1']);
  await expect(page.getByRole('option', { name: /École/ }).locator('mark')).toHaveText('École');

  await search(page).fill('du s');
  await expect(page.getByRole('option', { name: /École/ }).locator('mark')).toHaveText('du s');

  await search(page).fill('zebra');
  await expect(options(page)).toHaveText(['All projects']);
  await expect(page.getByRole('status').filter({ hasText: 'Nothing matches' })).toHaveText('Nothing matches “zebra”');

  await search(page).fill('soir');
  await page.getByRole('option', { name: /École/ }).click();
  await expect(trigger(page)).toHaveText('École du soir');
  await expect(trigger(page)).toBeFocused();
  await expect(list(page).getByRole('button')).toHaveText([/Evening classes/]);

  // Opened again, the search is empty and the pinned item brings everything back.
  await trigger(page).click();
  await expect(search(page)).toHaveValue('');
  await expect(page.getByRole('option', { name: /École/ })).toHaveAttribute('aria-selected', 'true');
  await page.getByRole('option', { name: 'All projects' }).click();
  await expect(trigger(page)).toHaveText('All projects');
});

test('the keyboard opens, moves, chooses and closes, and focus comes back to the trigger', async ({ page }) => {
  await openNotes(page, new NotesApi(notes()));
  await trigger(page).focus();
  await page.keyboard.press('ArrowDown');
  // It opens on the chosen item.
  await expect(search(page)).toBeFocused();
  await expect(page.getByRole('option', { name: 'All projects' })).toHaveAttribute('data-highlighted', '');
  await page.keyboard.press('ArrowDown');
  await expect(page.getByRole('option', { name: 'atlas 1' })).toHaveAttribute('data-highlighted', '');
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('ArrowUp');
  await expect(page.getByRole('option', { name: 'atlas 1' })).toHaveAttribute('data-highlighted', '');
  await page.keyboard.press('Enter');
  await expect(page.getByRole('listbox')).toHaveCount(0);
  await expect(trigger(page)).toHaveText('atlas');
  await expect(trigger(page)).toBeFocused();

  // Escape closes without choosing.
  await page.keyboard.press('Enter');
  await expect(search(page)).toBeFocused();
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('listbox')).toHaveCount(0);
  await expect(trigger(page)).toHaveText('atlas');
  await expect(trigger(page)).toBeFocused();

  // A letter typed on the trigger starts the search, and Enter takes the first match.
  await page.keyboard.type('wood');
  await expect(search(page)).toHaveValue('wood');
  await expect(options(page)).toHaveText(['All projects', 'woodshop 1']);
  await page.keyboard.press('Enter');
  await expect(trigger(page)).toHaveText('woodshop');
  await expect(trigger(page)).toBeFocused();
  await expect(list(page).getByRole('button')).toHaveText([/Tour of the workshop/]);
});

test.describe('on a touch screen', () => {
  test.use({ viewport: { width: 412, height: 915 }, hasTouch: true, isMobile: true });

  test('a sheet at the top holds the search and rows big enough to touch, and the keyboard waits', async ({ page }) => {
    await openNotes(page, new NotesApi(notes()), { ui: { mode: 'simple', tutorials: false } });
    await trigger(page).tap();
    const sheet = page.locator('[data-slot="search-select-content"]');
    await expect(sheet).toHaveAttribute('data-sheet', '');
    await expect(options(page)).toHaveCount(6);
    await expect(search(page)).not.toBeFocused();

    const box = (await sheet.boundingBox())!;
    expect(box.y).toBeLessThan(40);
    expect(box.y + box.height).toBeLessThanOrEqual(915 / 2);
    expect(box.width).toBeLessThanOrEqual(412);
    // Whole CSS pixels: a mobile viewport's scale makes a 44 px row measure 43.99998 in a bounding box.
    for (const height of await options(page).evaluateAll(rows => rows.map(row => (row as HTMLElement).offsetHeight))) {
      expect(height).toBeGreaterThanOrEqual(44);
    }
    expect(await search(page).evaluate(input => (input as HTMLElement).offsetHeight)).toBeGreaterThanOrEqual(44);

    await search(page).tap();
    await expect(search(page)).toBeFocused();
    await search(page).fill('book');
    await expect(options(page)).toHaveText(['All projects', 'bookworm 1']);
    await page.getByRole('option', { name: 'bookworm 1' }).tap();
    await expect(sheet).toHaveCount(0);
    await expect(trigger(page)).toHaveText('bookworm');
    await expect(list(page).getByRole('button')).toHaveText([/Weak passwords/]);
  });
});
