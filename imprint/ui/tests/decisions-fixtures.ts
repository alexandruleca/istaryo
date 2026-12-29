import type { Page, Route } from '@playwright/test';
import { base } from './ui-fixtures';

/** Made-up decisions as /api/agents/decisions answers them (decision_diary.py), and an API that filters, pages,
 * explains and deletes them. */

export const HOUR = 3600;
/** Noon today: the hours around it are the same day wherever the test runs. */
export const NOON = Math.floor(new Date().setHours(12, 0, 0, 0) / 1000);
export const DAY = 24 * HOUR;

export type Entry = ReturnType<typeof entry>;
type Question = { question: string; options: { label: string; detail: string }[]; recommended: number[]; chose: number[]; said: string; mend: number | null };

export function entry(id: string, at: number, given: Record<string, unknown> = {}) {
  return { id, at, source: 'request', outcome: 'allow', client: 'claude-code', project: 'shop', workspace: '', task: null as { id: string; title: string } | null,
    asked: '', command: '', tool: 'Bash', questions: [] as Question[], said: '', why: '', why_at: null as number | null, against: false, routine: false,
    answered_in: 'istaryo', answered_from: '', learned: null as { state: string; id: string; text: string; times: number } | null, ...given };
}
export const question = (text: string, options: string[], given: Partial<Question> = {}): Question =>
  ({ question: text, options: options.map(label => ({ label, detail: '' })), recommended: [0], chose: [], said: '', mend: null, ...given });
export const allow = (id: string, at: number, command: string, given = {}) => entry(id, at, { command, asked: 'Look around', routine: true, ...given });

const CACHE = 'Where should the cart keep its totals?';
export const SOME: Entry[] = [
  entry('d-deny', NOON - HOUR, { outcome: 'deny', command: 'npm install left-pad', asked: 'Add a package for padding', why: 'Write a small helper before adding a dependency.',
    learned: { state: 'active', id: 'g1', text: 'Write a small helper before adding a dependency.', times: 1 } }),
  entry('d-ask', NOON - 2 * HOUR, { source: 'question', outcome: 'answer', tool: 'AskUserQuestion', against: true,
    questions: [question(CACHE, ['In memory', 'In the database', 'In a file'], { chose: [1] })],
    learned: { state: 'recorded', id: 'r1', text: 'Chose …', times: 1 } }),
  allow('d-r1', NOON - 3 * HOUR, 'npm test'), allow('d-r2', NOON - 3 * HOUR - 60, 'git status'), allow('d-r3', NOON - 3 * HOUR - 120, 'ls src'),
  entry('d-board', NOON - DAY, { source: 'board', outcome: 'answer', client: '', tool: '', answered_in: '', workspace: 'default', project: 'site', against: true,
    task: { id: 'T-abc12', title: 'Change the export format' }, why: 'Customers read the old files.', why_at: NOON - HOUR,
    questions: [question('Which format should old exports keep?', ['Migrate on read', 'Keep the old format'], { chose: [1] })] }),
  entry('d-words', NOON - DAY - HOUR, { source: 'question', outcome: 'answer', tool: 'AskUserQuestion', answered_in: 'terminal',
    questions: [question('Which colour is the button?', ['Blue', 'Red'], { said: 'Green, it is our brand' })] }),
  entry('d-mend', NOON - 3 * DAY, { source: 'mend', outcome: 'follow_up', client: '', tool: '', answered_in: '', workspace: 'default', against: true,
    task: { id: 'T-fgh34', title: 'Name the export' }, asked: 'Description: name it after the date (the file list sorts by it)', said: 'Name it after the customer' }),
  entry('d-long', NOON - 3 * DAY - HOUR, { outcome: 'allow_always', command: 'for f in src/*.py; do\n  python -m json.tool "$f"\ndone', asked: 'Check every file', why: 'It only reads.' }),
];

const KINDS = { against: (e: Entry) => e.against, why: (e: Entry) => !!e.why, learned: (e: Entry) => !!e.learned };

export async function mockDecisions(page: Page, all: Entry[] = SOME, { lines = 50, mode = 'advanced' as 'simple' | 'advanced', tutorials = false } = {}) {
  await base(page, { mode, tutorials });
  const state = { entries: all.map(e => ({ ...e })), requests: [] as string[], explained: [] as unknown[], deleted: [] as string[] };
  await page.route(/\/api\/agents\/decisions(\?|$)/, (route: Route) => {
    const asked = new URL(route.request().url()).searchParams;
    state.requests.push(asked.toString());
    const [q, project, show, before] = ['q', 'project', 'show', 'before'].map(name => asked.get(name) ?? '');
    let found = state.entries.filter(e => (!project || e.project === project) && (!q || JSON.stringify(e).toLowerCase().includes(q.toLowerCase())));
    const counts = { all: found.length, against: found.filter(KINDS.against).length, why: found.filter(KINDS.why).length, learned: found.filter(KINDS.learned).length };
    if (show) found = found.filter(KINDS[show as keyof typeof KINDS]);
    if (before) found = found.filter(e => e.at < Number(before));
    const shown = found.slice(0, lines);
    return route.fulfill({ json: { entries: shown, counts, total: state.entries.length, projects: [...new Set(state.entries.map(e => e.project))].sort(),
      next: shown.length < found.length ? String(shown.at(-1)!.at) : null } });
  });
  await page.route(/\/api\/agents\/decisions\/[^/?]+\/why$/, route => {
    const id = new URL(route.request().url()).pathname.split('/').at(-2)!;
    const why = route.request().postDataJSON().why.replace('hunter2', '[REDACTED]');
    state.explained.push([id, route.request().postDataJSON()]);
    const held = state.entries.find(e => e.id === id)!;
    Object.assign(held, { why, why_at: why ? NOON : null, routine: false });
    return route.fulfill({ json: { id, why, why_at: held.why_at } });
  });
  await page.route(/\/api\/agents\/decisions\/[^/?]+$/, route => {
    const id = new URL(route.request().url()).pathname.split('/').at(-1)!;
    state.deleted.push(id);
    state.entries = state.entries.filter(e => e.id !== id);
    return route.fulfill({ json: { deleted: id } });
  });
  return state;
}
