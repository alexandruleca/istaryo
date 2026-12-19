// A session's conversation as the page shows it, ported from Live's panel
// (imprint/ui/src/components/agents/conversation.tsx and format.ts), so a
// controller reads the same rows the dashboard shows.

/** The conversation's entries and the person's messages, in time order; each
 * tool call carries its result, and results are not shown on their own. An
 * entry without a time takes the one before it. */
export function rows(entries, messages, answers = []) {
  const results = new Map(entries.filter(e => e.kind === 'result' && e.call).map(e => [e.call, e]));
  const shown = [];
  let last = 0;
  for (const entry of entries) {
    if (entry.kind === 'result') continue;
    last = Math.max(last, entry.at ?? 0);
    shown.push({type: 'entry', at: last, entry, result: entry.kind === 'tool' && entry.call ? results.get(entry.call) : undefined});
  }
  for (const message of messages) shown.push({type: 'message', at: message.sent_at, message});
  for (const entry of answers) shown.push({type: 'entry', at: entry.at ?? 0, entry});
  return shown.map((row, i) => ({row, i})).sort((a, b) => a.row.at - b.row.at || a.i - b.i).map(({row}) => row);
}

/** A poll's entries merged into those shown: one already shown is replaced
 * where it stands, and hosted entries keep their order ``n``. */
export function merged(current, found) {
  if (!found?.length) return current;
  const where = new Map(current.map((e, i) => [e.id, i]));
  const shown = [...current];
  for (const entry of found) {
    const i = where.get(entry.id);
    if (i === undefined) {
      where.set(entry.id, shown.length);
      shown.push(entry);
    } else {
      shown[i] = entry;
    }
  }
  return shown.every(e => typeof e.n === 'number') ? shown.sort((a, b) => a.n - b.n) : shown;
}

/** Where a message got to, in words (ADR 0245). */
export function messageState(message) {
  if (message.state === 'delivered') {
    return message.via === 'inbox' ? 'Delivered as a peer message'
      : message.via === 'tool' ? 'Told after its next tool call'
      : message.via === 'prompt' ? 'Told with its next prompt' : 'Told on its next Istaryo reply';
  }
  if (message.state === 'held') return 'Held by Claude Code: approve it in the session. Also waiting for its next tool call';
  if (message.state === 'refused') return "Refused by Claude Code's inbox. Waiting for its next tool call";
  if (message.state === 'failed') return 'Its inbox could not be reached. Waiting for its next tool call';
  return 'Waiting for its next tool call';
}

/** "12:04", or the day and time for an earlier day. */
export function when(seconds, now = Date.now() / 1000) {
  if (!seconds) return '';
  const date = new Date(seconds * 1000);
  const time = date.toLocaleTimeString(undefined, {hour: '2-digit', minute: '2-digit'});
  return new Date(now * 1000).toDateString() === date.toDateString() ? time
    : `${date.toLocaleDateString(undefined, {month: 'short', day: 'numeric'})} ${time}`;
}

/** "4 min", "2 h": how long ago, for a card. */
export function ago(seconds, now = Date.now() / 1000) {
  const gone = Math.max(0, now - seconds);
  if (gone < 60) return 'now';
  if (gone < 3600) return `${Math.floor(gone / 60)} min`;
  if (gone < 86400) return `${Math.floor(gone / 3600)} h`;
  return `${Math.floor(gone / 86400)} d`;
}
