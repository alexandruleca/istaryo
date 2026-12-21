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

/** One of read/status's syncing pairs. */
type StatusPair = { name: string; workspace: string; last?: number | null; checked?: number | null; error?: string };

/** read/peers for the same pairs, as the phone's Python answers it: sync_pairs.pairs(public=True), the desktop's
 * PairedDevice that the tablet's device cards read (ADR 0553). */
export function phonePeers(pairs: StatusPair[] = []) {
  const now = Math.floor(Date.now() / 1000);
  return pairs.map((pair, i) => ({
    id: `pair-${i}`, peer: { hostname: pair.name, fingerprint: `fp${i}`, os: 'Windows', user: 'ada' },
    workspace: 'default', remote_workspace: pair.workspace, relay: 'wss://relay.example.org', direction: 'both',
    enabled: true, lets_peer_answer: false, lets_peer_start: false, state: 'active', created_at: now,
    last_seen: pair.last ?? now, last_sync: pair.last ?? null, last_checked: pair.checked ?? null, last_error: pair.error ?? '',
  }));
}
