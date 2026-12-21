import { expect, type Page } from '@playwright/test';
import { fakePhone } from './phone-fixtures';

// Ranyar's skills and personas as satellite_http.py answers its page
// (read/skills, read/skill and change/save-skill, T-n75c2): the desktop's
// /api/skills shapes, an edit refused unless it is at the hash the page showed
// and changes only SKILL.md or PERSONA.md, and the item returned. Invented data.

export const NOW = Math.floor(Date.now() / 1000);

export type Item = {
  id: string; kind: 'skill' | 'persona'; name: string; description: string; hash: string;
  state: 'active' | 'disabled' | 'retired'; origin: string; device: string; created_at: number; updated_at: number;
  paths: string[]; size: number; shadowed: boolean; files: Record<string, string>;
  fork_of?: string; fork?: string; builtin_changed?: boolean; difference?: string;
  history?: { hash: string; state: string; device: string; updated_at: number; replaced_at: number; paths: string[] }[];
};

const MAIN = { skill: 'SKILL.md', persona: 'PERSONA.md' } as const;
export const file = (name: string, description: string, body: string) => `---\nname: ${name}\ndescription: ${description}\n---\n\n${body}\n`;
export const ID = {
  release: 'a'.repeat(32), trip: 'b'.repeat(32), reviewer: 'c'.repeat(32), tasks: 'e'.repeat(32), builtin: 'g'.repeat(32),
  fork: 'h'.repeat(32), retired: 'k'.repeat(32), writer: 'm'.repeat(32),
};

function item(id: string, kind: Item['kind'], name: string, description: string, body: string, fields: Partial<Item> = {}): Item {
  const files = { [MAIN[kind]]: file(name, description, body), ...fields.files };
  return { id, kind, name, description, hash: `h-${id.slice(0, 4)}-1`, state: 'active', origin: 'user', device: 'Studio PC',
    created_at: NOW - 86400 * 20, updated_at: NOW - 86400 * 2, paths: Object.keys(files), size: 400, shadowed: false,
    ...fields, files };
}

/** One of each kind of row the desktop's list shows. */
export function items(): Item[] {
  return [
    item(ID.release, 'skill', 'cut-a-release', 'Cut a release: bump the version, tag it and write the notes.',
      'Bump the version, tag it and write the release notes.', {
        files: { 'scripts/tag.sh': 'git tag -s "v$1" -m "Release $1"\n' },
        history: [{ hash: 'h-old', state: 'active', device: 'Studio PC', updated_at: NOW - 86400 * 6, replaced_at: NOW - 86400 * 2,
          paths: ['SKILL.md', 'scripts/tag.sh'] }],
      }),
    item(ID.trip, 'skill', 'plan-a-trip', 'Plan a trip: trains first, then a hotel near the station.', 'Look for trains first.',
      { state: 'disabled' }),
    item(ID.reviewer, 'persona', 'code-reviewer', 'Reviews a diff for correctness bugs before it is committed.',
      'You review diffs for real defects, and say how sure you are.', { origin: 'adopted' }),
    item(ID.writer, 'persona', 'release-writer', 'Writes release notes people read.', 'Lead with what changed for the reader.'),
    item(ID.tasks, 'skill', 'board-tasks', 'Use the Board: claim a Task, checkpoint it, hand it off.', 'Take a Ready Task.',
      { origin: 'builtin', device: '', fork: '' }),
    item(ID.builtin, 'skill', 'memory-first', 'Search the memory before reading files.', 'Search first.',
      { origin: 'builtin', device: '', shadowed: true, fork: ID.fork }),
    item(ID.fork, 'skill', 'memory-first', 'Search the memory before reading files.', 'Search when unsure.', {
      fork_of: ID.builtin, builtin_changed: true,
      difference: '--- fork/SKILL.md\n+++ built-in/SKILL.md\n@@ -6 +6 @@\n-Search when unsure.\n+Search first.\n',
    }),
    item(ID.retired, 'skill', 'old-standup', 'Write the standup notes.', 'Yesterday, today, blockers.', { state: 'retired' }),
  ];
}

/** An item as the list answers it: without its files, history or difference. */
function listed(store: Item[]) {
  return store.map(item => {
    const row: Partial<Item> = { ...item };
    delete row.files;
    delete row.difference;
    delete row.history;
    return row;
  });
}

/** read/skills: the desktop's /api/skills shape, with no report: the phone writes into no client's folders. */
export const skillsView = (store: Item[]) => ({
  items: listed(store), report: null, kinds: ['skill', 'persona'], main: MAIN,
  max_name: 64, max_description: 1024, max_file: 262144, max_total: 1048576,
});

export const STATUS = (last: number) => ({ pairs: [{ name: 'Studio PC', workspace: 'team', last, error: '', active: false }], pairing: {}, push: null });

/** Ranyar unlocked on a fake phone that keeps these skills and personas. */
export async function openPhone(page: Page) {
  const store = items();
  let clock = 1;
  const views: Record<string, unknown> = {
    status: STATUS(NOW - 120), live: [], needs: [], skills: skillsView(store),
    skill: ({ id }: { id: string }) => {
      const held = store.find(i => i.id === id)!;
      return { ...held, history: held.history ?? [], difference: held.difference ?? '' };
    },
  };
  const phone = await fakePhone(page, views);
  const saves: Record<string, unknown>[] = [];
  await page.route('**/api/satellite/change/save-skill', async route => {
    const body = route.request().postDataJSON();
    saves.push(body);
    if (!body.id) {
      const added = item(`n${store.length}`.padEnd(32, '0'), body.kind, body.name, body.description, body.text, { device: 'Tablet' });
      store.push(added);
      views.skills = skillsView(store);
      return route.fulfill({ json: added });
    }
    const held = store.find(i => i.id === body.id)!;
    const main = MAIN[held.kind];
    if (held.origin === 'builtin' || held.hash !== body.hash) {
      return route.fulfill({ status: 400, json: { error: 'This item is read-only or has changed. Open it again.' } });
    }
    const others = (files: Record<string, string>) => JSON.stringify(Object.entries(files).filter(([path]) => path !== main).sort());
    if (others(body.files) !== others(held.files)) {
      return route.fulfill({ status: 400, json: { error: `This device edits only ${main}; your laptop changes its other files.` } });
    }
    Object.assign(held, { files: body.files, hash: `${held.hash}-${++clock}`, updated_at: NOW, device: 'Tablet' });
    views.skills = skillsView(store);
    await route.fulfill({ json: held });
  });
  await page.goto('/satellite/#dashboard=unlock');
  const width = page.viewportSize()!.width;
  await expect(page.getByRole('heading', { name: width >= 768 ? 'Home' : 'Ranyar', level: 1 })).toBeVisible();
  const reads = () => phone.asked.filter(path => path === 'read/skills').length;
  return { ...phone, views, store, saves, reads };
}

/** Skills and personas: in the sidebar on a landscape tablet, through Menu in portrait, under More on a phone. */
export async function skillsPage(page: Page) {
  const width = page.viewportSize()!.width;
  const name = /^Skills and personas(,|$)/;
  if (width >= 1024) {
    await page.getByRole('complementary').getByRole('button', { name }).click();
  } else if (width >= 768) {
    await page.getByRole('button', { name: 'Menu', exact: true }).click();
    await page.getByRole('dialog', { name: 'Menu' }).getByRole('button', { name }).click();
  } else {
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: /^More/ }).click();
    await page.getByRole('navigation', { name: 'More pages' }).getByRole('button', { name }).click();
  }
  await expect(page.getByRole('heading', { name: /^Skills and personas/, level: 1 })).toBeVisible();
}
