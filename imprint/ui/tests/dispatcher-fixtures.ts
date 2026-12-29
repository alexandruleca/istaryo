// A paired device's Dispatcher, for the Board's strip and for Ranyar's Agents page (ADRs 0681, 0698).
export type Paired = { fingerprint: string; name: string; state: string; why: string | null; pair: string; workspace: string;
  roles: string[]; mend_decides: boolean; keep: boolean; unknown?: boolean };
export type Change = { roles?: string[]; role_clients?: Record<string, string>; mend_decides?: boolean; keep?: boolean;
  limits?: Record<string, number> };

/** A paired device's Dispatcher as this device lists it (`remote_dispatch.devices`). */
export const paired = (over: Partial<Paired> = {}): Paired => ({ fingerprint: 'aaaaaaaa', name: 'Buildbox', state: 'ready', why: null,
  pair: `pair-${over.fingerprint ?? 'aaaaaaaa'}`, workspace: 'default', roles: ['work'], mend_decides: false, keep: false, ...over });

const limit = (value: number, low = 0, high = 1000, fixed = false) => ({ value, low, high, fixed });

/** What a paired device answers: its switches, limits and counts (`remote_dispatch.view`). */
export function elsewhere(over: Record<string, unknown> = {}) {
  return {
    roles: ['work'], role_clients: {} as Record<string, string>, mend_decides: false, keep: false, board: true,
    all_roles: ['mend', 'review', 'work', 'refine', 'land'], clients: ['claude-code', 'codex'],
    limits: { 'dispatch.concurrency': limit(1, 0, 8), 'dispatch.daily_limit': limit(20, 0, 500),
      'dispatch.mend.daily_limit': limit(4, 0, 100), 'dispatch.session_minutes': limit(90, 5, 1440),
      'dispatch.failure_limit': limit(3, 0, 50), 'dispatch.review_rounds': limit(2, 1, 20),
      'dispatch.unlanded_limit': limit(5, 0, 100, true) } as Record<string, ReturnType<typeof limit>>,
    held: null, running: 2, today: 7, mend_today: 1, ...over,
  };
}

/** That device after `change`, as it answers one. */
export function changed(there: ReturnType<typeof elsewhere>, { limits, role_clients, ...rest }: Change) {
  Object.assign(there, rest);
  there.role_clients = { ...there.role_clients, ...role_clients };
  for (const [key, value] of Object.entries(limits ?? {})) there.limits[key] = { ...there.limits[key], value };
  return there;
}
