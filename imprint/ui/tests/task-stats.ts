import { expect, type Page } from '@playwright/test';
import type { TaskStats } from '../src/lib/api';

/** The same Board report over the dashboard API and Ranyar's read/stats. */
export function taskStats(project?: string): TaskStats {
  const days = (first: number, week: number, last: number) => [first, ...Array(22).fill(0), week, 0, 0, 0, 0, 0, last];
  return {
    project: project || null, projects: ['shop', 'old project'],
    periods: [
      { days: 1, new: 11, started: 5, review: 4, landed: 3, unknown: 1 },
      { days: 7, new: 18, started: 13, review: 9, landed: 7, unknown: 2 },
      { days: 30, new: 48, started: 33, review: 24, landed: project ? 7 : 17, unknown: 2 },
    ],
    daily: {
      new: days(30, 7, 11), started: days(20, 8, 5), review: days(15, 5, 4),
      landed: days(project ? 0 : 10, 4, 3), unknown: days(0, 1, 1),
    },
  };
}

export async function checkStatistics(page: Page) {
  await page.getByRole('button', { name: 'Statistics', exact: true }).click();
  const card = page.getByRole('dialog', { name: 'Task statistics' });
  const period = (name: string) => card.getByRole('button', { name });
  const bars = card.getByRole('img');
  await expect(period('7 days')).toHaveAttribute('aria-pressed', 'true');
  await expect(card.locator('strong')).toHaveText(['18', '13', '9', '7']);
  await expect(bars).toHaveCount(4);
  await expect(bars.first()).toHaveAccessibleName('New per day, oldest first: 7, 0, 0, 0, 0, 0, 11');
  await expect(card).toContainText('2 Done Tasks could not be checked');
  await expect(card).toContainText('merged by hand');
  await period('24 hours').click();
  await expect(card.locator('strong')).toHaveText(['11', '5', '4', '3']);
  await expect(card).toContainText('1 Done Task could not be checked');
  await expect(bars.last().locator('span')).toHaveCount(7);
  await period('30 days').click();
  await expect(card.locator('strong')).toHaveText(['48', '33', '24', '17']);
  await expect(bars.last().locator('span')).toHaveCount(30);
  const project = card.getByRole('combobox', { name: 'Project' });
  await expect(project).toHaveText('All projects');
  await expect.poll(() => project.getByText('All projects').evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  await project.click();
  await page.getByRole('option', { name: 'old project' }).click();
  await expect(card.locator('strong')).toHaveText(['48', '33', '24', '7']);
  await expect(bars.last()).toHaveAccessibleName(/^Landed per day, oldest first: 0,/);
  expect(await card.evaluate(node => node.scrollWidth <= node.clientWidth)).toBe(true);
  return card;
}
