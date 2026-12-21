import { expect, type Page } from '@playwright/test';

/** A tablet gives the page its own heading and the desktop width. A phone
 * keeps its one title in the top bar. */
export async function expectPageFrame(page: Page, title: string, maxWidth: number) {
  const tablet = page.viewportSize()!.width >= 768;
  const options = { name: title, level: 1, exact: true };
  const header = page.locator(tablet ? '[data-tour="page-header"]' : 'header:not([data-tour="page-header"])');
  await expect(header.getByRole('heading', options)).toBeVisible();
  await expect(page.getByRole('heading', options)).toHaveCount(1);
  const room = await page.locator('#satellite-page').evaluate(el => el.clientWidth);
  await expect.poll(() => page.locator('#satellite-page > div').evaluate(el => el.clientWidth))
    .toBe(Math.min(room, maxWidth));
}

/** read/board as the phone's Python answers it: the desktop's BoardData from
 * the phone's synced Board, with its Features beside the columns. */
type Card = { id: string; project: string; status: string; title: string; priority?: string };

const STATUSES = ['backlog', 'ready', 'in_progress', 'review', 'done', 'cancelled'];

export function phoneBoard(tasks: Card[] = [], features: Card[] = []) {
  const projects = [...new Set([...tasks, ...features].map(t => t.project))].sort();
  return {
    workspace: 'default',
    columns: Object.fromEntries(STATUSES.map(status => [status, tasks.filter(t => t.status === status)])),
    total: tasks.length,
    options: { projects, tags: [], assignees: [], holders: [], features: features.map(f => ({ id: f.id, title: f.title })) },
    autonomy: 'ready',
    features,
  };
}
