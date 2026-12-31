import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, type Page } from '@playwright/test';

// Ranyar's local reader for its Artifacts, as satellite_http.py answers the
// page (read/artifacts, read/artifact, change/artifact-comment), and its
// server for a Version's files, as satellite_files.py serves them to the
// viewer's sandboxed frames: deck.js added to a deck's entry when a frame
// opens it, under a policy that keeps the frame at an opaque origin.

const DECK_JS = readFileSync(join(__dirname, '..', '..', 'artifacts', 'deck.js'), 'utf8');
export const NOW = Math.floor(Date.now() / 1000);
export const KEY = 'a1'.repeat(32);
export const AGENT = { kind: 'agent', name: 'Ada', client: 'claude-code', device: 'ws', device_name: 'Workstation' };
const PERSON = { kind: 'user', device: 'ph', device_name: 'Tablet' };

export type FakeVersion = {
  id: string; number: number; note?: string; at?: number; files: Record<string, string>; entry?: string; kept?: boolean; pruned?: boolean;
};
export type FakeComment = { id: string; version: string; text: string; at: number; visitor?: string; pin?: boolean; state?: 'open' | 'resolved' };
/** A Public link as read/artifact lists it, without its address. */
export type FakeLink = { link: string; version: string; expires_at?: number; views?: number; revoked?: boolean };
export type FakeArtifact = {
  links?: FakeLink[];
  id: string; title: string; description: string; kind: string; project: string; versions: FakeVersion[]; comments: FakeComment[];
};

const TYPES: Record<string, string> = { html: 'text/html', json: 'application/json', md: 'text/markdown', css: 'text/css', svg: 'image/svg+xml', mmd: 'text/plain', py: 'text/plain' };
const typeOf = (path: string) => TYPES[path.split('.').pop()!] ?? 'application/octet-stream';
const entryOf = (artifact: FakeArtifact, version: FakeVersion) => version.entry
  ?? (artifact.kind === 'canvas' ? 'board.json' : Object.keys(version.files).find((path) => path !== 'notes.json')!);

function versionShape(artifact: FakeArtifact, version: FakeVersion) {
  const files = Object.entries(version.files).filter(([path]) => path !== 'notes.json' || artifact.kind === 'deck');
  return {
    id: version.id, number: version.number, note: version.note ?? '', at: version.at ?? NOW - 3600 * (10 - version.number), by: AGENT,
    task: null, kind: artifact.kind, entry: entryOf(artifact, version), parent: null, restored_from: null, kept: !!version.kept,
    pruned: !!version.pruned, thumbnail: false, shared: 0, concurrent: false,
    files: files.map(([path, text]) => ({ path, size: text.length, type: typeOf(path) })), size: files.reduce((n, [, text]) => n + text.length, 0),
    link: `http://127.0.0.1:8420/artifacts/?id=${artifact.id}&v=${version.id}`,
    view: `/artifact/${KEY}/${artifact.id}/${version.id}/${entryOf(artifact, version)}`,
    presents: null,
  };
}

function linkShape(artifact: FakeArtifact, { link, version, expires_at = NOW + 86400, views = 0, revoked }: FakeLink) {
  const by = { ...PERSON, device_name: 'Workstation' };
  return {
    link, version, number: artifact.versions.find((v) => v.id === version)!.number, host: 'quentistaryo.com', expires_at, created_at: NOW - 600,
    created_by: by, views, ended: revoked ? { reason: 'revoked', at: NOW, by: PERSON } : null, live: !revoked && expires_at > NOW,
  };
}

function card(artifact: FakeArtifact) {
  const latest = artifact.versions[0];
  return {
    id: artifact.id, title: artifact.title, description: artifact.description, kind: artifact.kind, project: artifact.project, tags: [],
    pinned: false, created_at: NOW - 86400 * 3, updated_at: latest.at ?? NOW - 600, number: latest.number, latest: latest.id, by: AGENT,
    created_by: AGENT, thumbnail: false, link: `http://127.0.0.1:8420/artifacts/?id=${artifact.id}`, latest_note: latest.note ?? '',
    comments_open: artifact.comments.filter((c) => (c.state ?? 'open') === 'open').length, links_live: 0, demos: 0,
  };
}

function discussion(artifact: FakeArtifact, shown: FakeVersion) {
  const numbers = new Map(artifact.versions.map((v) => [v.id, v.number]));
  const comments = artifact.comments.map((c) => ({
    id: c.id, version: c.version, number: numbers.get(c.version)!, text: c.text,
    author: c.visitor ? { kind: 'visitor', name: c.visitor, link: 'L-share' } : { kind: 'person' },
    pin: c.pin ? { type: 'element', path: 'section:nth-of-type(1)', x: 0.4, y: 0.3 } : null, here: null,
    where: !c.pin ? 'whole' : c.version === shown.id ? 'own' : 'carried', state: c.state ?? 'open', at: c.at, by: c.visitor ? AGENT : PERSON,
    resolved: c.state === 'resolved' ? { at: c.at + 60, by: PERSON } : null, addressed: [],
  }));
  return { artifact: artifact.id, version: shown.id, number: shown.number, open: comments.filter((c) => c.state === 'open').length, comments };
}

/** Opens Ranyar with these Artifacts on the phone, and `more` answers by their view's name, or functions of what was
 * asked, whose error is the view's; gives the writes the page sends to the local backend. */
export async function phoneArtifacts(page: Page, artifacts: FakeArtifact[], more: Record<string, unknown> = {}) {
  const writes: [string, Record<string, unknown>][] = [];
  const reads: Record<string, unknown>[] = [];
  const data: Record<string, unknown> = {
    status: { pairs: [{ name: 'Workstation', workspace: 'team', last: NOW - 120, error: '', active: false }], pairing: {}, push: null },
    live: [], needs: [], board: [], history: [], core: [], skills: [], shares: [],
    artifacts: artifacts.map(card),
    'artifact-thumbnail': { type: null, image: null, missing: 'none yet' },
    ...more,
  };
  await page.route('**/api/**', async (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    expect(req.headers()['x-imprint-dashboard']).toBe('unlock');
    const name = path.split('/').pop()!;
    const body = (req.postDataJSON() ?? {}) as Record<string, string>;
    if (path === '/api/satellite/change/artifact-comment') {
      writes.push([name, body]);
      const artifact = artifacts.find((a) => a.id === body.id)!;
      artifact.comments.push({ id: `C-new${artifact.comments.length}`, version: body.version, text: body.text, at: NOW });
      return route.fulfill({ json: null });
    }
    if (path.includes('/change/')) writes.push([name, body]);
    if (path === '/api/satellite/read/artifact') {
      reads.push(body);
      const artifact = artifacts.find((a) => a.id === body.id);
      if (!artifact) return route.fulfill({ status: 400, json: { error: `${body.id} is not on this device.` } });
      const asked = artifact.versions.find((v) => v.id === body.version);
      const shown = asked ?? artifact.versions[0];
      const path = body.path || entryOf(artifact, shown);
      const text = shown.files[path];
      if (text === undefined) return route.fulfill({ status: 400, json: { error: `v${shown.number} of ${artifact.id} has no file ${path}` } });
      return route.fulfill({ json: {
        ...card(artifact), title: artifact.title, version: shown.id, path, files: Object.keys(shown.files), type: typeOf(path), image: null,
        text, comments: artifact.comments.filter((c) => c.version === shown.id).map((c) => c.text),
        versions: artifact.versions.map((v) => versionShape(artifact, v)), discussion: discussion(artifact, shown),
        absent: body.version && !asked ? body.version : null, links: (artifact.links ?? []).map((link) => linkShape(artifact, link)),
      } });
    }
    const answer = data[name];
    if (typeof answer !== 'function') return route.fulfill({ json: answer ?? {} });
    try {
      return await route.fulfill({ json: await answer(body) ?? null });
    } catch (error) {
      return route.fulfill({ status: 400, json: { error: (error as Error).message } });
    }
  });
  const served: string[] = [];
  await page.route('**/artifact/**', async (route) => {
    const url = new URL(route.request().url());
    const [, , key, id, version, ...rest] = url.pathname.split('/');
    const artifact = artifacts.find((a) => a.id === id);
    const shown = artifact?.versions.find((v) => v.id === version);
    const path = rest.join('/');
    const text = path === 'notes.json' ? undefined : shown?.files[path];
    served.push(url.pathname + url.search);
    if (key !== KEY || !artifact || !shown || text === undefined) return route.fulfill({ status: 404, body: 'Not found' });
    const own = `${url.origin}/artifact/${KEY}/${id}/${version}/`;
    const opened = route.request().resourceType() === 'document';
    const body = opened && artifact.kind === 'deck' && path === entryOf(artifact, shown)
      ? text.replace('</body>', () => `<script data-imprint-deck>${DECK_JS}</script></body>`) : text;
    return route.fulfill({ status: 200, body, headers: {
      'Content-Type': `${typeOf(path)}; charset=utf-8`, 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer',
      'Content-Security-Policy': [`default-src 'none'`, `script-src ${own} 'unsafe-inline'`, `style-src ${own} 'unsafe-inline'`,
        `img-src ${own} data:`, `font-src ${own} data:`, `connect-src ${own}`, `form-action 'none'`, `base-uri 'none'`,
        `frame-ancestors ${url.origin}`, 'sandbox allow-scripts'].join('; '),
    } });
  });
  await page.goto('about:blank');
  await page.goto('/satellite/#dashboard=unlock');
  // A phone names Home in its top bar; from 768 px the page frame's header does (ADR 0559).
  await expect(page.getByRole('heading', { name: /^(Ranyar|Home)$/, level: 1 })).toBeVisible();
  return { writes, reads, served };
}

/** The Artifacts page in one tap (sidebar) or two (Menu or More), then the Artifact by its title. The library is
 * T-kmp10's: any of its layouts shows the title. */
export async function openArtifact(page: Page, title: string) {
  const width = page.viewportSize()!.width;
  if (width >= 1024) {
    await page.getByRole('complementary').getByRole('button', { name: /^Artifacts(,|$)/ }).first().click();
  } else if (width >= 768) {
    await page.getByRole('button', { name: 'Menu', exact: true }).click();
    await page.getByRole('dialog', { name: 'Menu' }).getByRole('button', { name: /^Artifacts(,|$)/ }).first().click();
  } else {
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'More', exact: true }).click();
    await page.getByRole('navigation', { name: 'More pages' }).getByRole('button', { name: /^Artifacts(,|$)/ }).click();
  }
  await page.getByText(title, { exact: true }).first().click();
  await expect(page.getByRole('region', { name: 'Artifact' })).toBeVisible();
}

/** Every control in the open Artifact that is smaller than a finger: none, for 44 px targets. */
export function smallTargets(page: Page) {
  // Base UI keeps the chosen Version in a visually hidden input beside the visible picker button.
  return page.locator('[data-artifact-viewer]').locator('button, select, summary, textarea, input:not([aria-hidden=true]), [role=tab]').evaluateAll((elements) => elements.flatMap((element) => {
    const box = element.getBoundingClientRect();
    if (!box.width || !box.height || getComputedStyle(element).visibility === 'hidden' || element.closest('[inert]')) return [];
    return box.width < 43.5 || box.height < 43.5
      ? [`${element.tagName} "${(element.getAttribute('aria-label') || element.textContent || '').trim().slice(0, 30)}" ${box.width}x${box.height}`] : [];
  }));
}
