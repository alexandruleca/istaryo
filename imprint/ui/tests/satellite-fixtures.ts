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
