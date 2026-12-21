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

// ── The rows' look, shared with the dashboard's conversation component ──
// (imprint/ui/src/components/conversation): lucide's icons, picked by tool
// name, and the lines an edit changes.

/** Lucide's icon outlines (24 × 24, stroked), as the dashboard draws them. */
export const ICONS = {
  file: [['path', {d: 'M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z'}],
    ['path', {d: 'M14 2v5a1 1 0 0 0 1 1h5'}], ['path', {d: 'M10 9H8'}], ['path', {d: 'M16 13H8'}], ['path', {d: 'M16 17H8'}]],
  edit: [['path', {d: 'M12.659 22H18a2 2 0 0 0 2-2V8a2.4 2.4 0 0 0-.706-1.706l-3.588-3.588A2.4 2.4 0 0 0 14 2H6a2 2 0 0 0-2 2v9.34'}],
    ['path', {d: 'M14 2v5a1 1 0 0 0 1 1h5'}],
    ['path', {d: 'M10.378 12.622a1 1 0 0 1 3 3.003L8.36 20.637a2 2 0 0 1-.854.506l-2.867.837a.5.5 0 0 1-.62-.62l.836-2.869a2 2 0 0 1 .506-.853z'}]],
  terminal: [['path', {d: 'm7 11 2-2-2-2'}], ['path', {d: 'M11 13h4'}], ['rect', {width: '18', height: '18', x: '3', y: '3', rx: '2', ry: '2'}]],
  search: [['path', {d: 'm21 21-4.34-4.34'}], ['circle', {cx: '11', cy: '11', r: '8'}]],
  globe: [['circle', {cx: '12', cy: '12', r: '10'}], ['path', {d: 'M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20'}], ['path', {d: 'M2 12h20'}]],
  wrench: [['path', {d: 'M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.106-3.105c.32-.322.863-.22.983.218a6 6 0 0 1-8.259 7.057l-7.91 7.91a1 1 0 0 1-2.999-3l7.91-7.91a6 6 0 0 1 7.057-8.259c.438.12.54.662.219.984z'}]],
  bot: [['path', {d: 'M12 8V4H8'}], ['rect', {width: '16', height: '12', x: '4', y: '8', rx: '2'}], ['path', {d: 'M2 14h2'}],
    ['path', {d: 'M20 14h2'}], ['path', {d: 'M15 13v2'}], ['path', {d: 'M9 13v2'}]],
  todo: [['path', {d: 'M13 5h8'}], ['path', {d: 'M13 12h8'}], ['path', {d: 'M13 19h8'}], ['path', {d: 'm3 17 2 2 4-4'}],
    ['rect', {x: '3', y: '4', width: '6', height: '6', rx: '1'}]],
  context: [['path', {d: 'M22 17a2 2 0 0 1-2 2H6.828a2 2 0 0 0-1.414.586l-2.202 2.202A.71.71 0 0 1 2 21.286V5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2z'}],
    ['path', {d: 'M7 11h10'}], ['path', {d: 'M7 15h6'}], ['path', {d: 'M7 7h8'}]],
  layers: [['path', {d: 'M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83z'}],
    ['path', {d: 'M2 12a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 12'}],
    ['path', {d: 'M2 17a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 17'}]],
  chevron: [['path', {d: 'm9 18 6-6-6-6'}]],
  up: [['path', {d: 'm5 12 7-7 7 7'}], ['path', {d: 'M12 19V5'}]],
  shield: [['path', {d: 'M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z'}],
    ['path', {d: 'M9.1 9a3 3 0 0 1 5.82 1c0 2-3 3-3 3'}], ['path', {d: 'M12 17h.01'}]],
  question: [['path', {d: 'M2.992 16.342a2 2 0 0 1 .094 1.167l-1.065 3.29a1 1 0 0 0 1.236 1.168l3.413-.998a2 2 0 0 1 1.099.092 10 10 0 1 0-4.777-4.719'}],
    ['path', {d: 'M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3'}], ['path', {d: 'M12 17h.01'}]],
};

/** An agent client's tool, by the name its transcript gives it, to an icon (as the dashboard's agentToolIcon). */
export function toolIcon(tool) {
  if (!tool) return 'context';
  if (/todo/i.test(tool)) return 'todo';
  if (/^(read|view|cat|read_file|readfile)$/i.test(tool)) return 'file';
  if (/edit|write|patch|str_replace|create_file|delete_file/i.test(tool)) return 'edit';
  if (/^(bash|shell|exec|exec_command|run_terminal_cmd|terminal|local_shell|powershell)$/i.test(tool)) return 'terminal';
  if (/grep|glob|search|^find|^ls$|^list/i.test(tool)) return 'search';
  if (/fetch|web|url|browse/i.test(tool)) return 'globe';
  if (/^(task|agent|subagent)$/i.test(tool)) return 'bot';
  return 'wrench';
}

const lineCount = text => (typeof text === 'string' && text ? text.split('\n').length : 0);

function patchCounts(patch) {
  let added = 0;
  let removed = 0;
  for (const line of patch.split('\n')) {
    if (line.startsWith('+') && !line.startsWith('+++')) added += 1;
    else if (line.startsWith('-') && !line.startsWith('---')) removed += 1;
  }
  return {added, removed};
}

/** The lines an edit adds and removes, read from the call's input where it is
 * whole (the dashboard's diffCounts): Claude Code's Edit, MultiEdit and Write,
 * Codex's patches. A shortened input is no longer JSON and gets no counts. */
export function diffCounts(tool, input) {
  if (!tool || !input) return {};
  if (input.startsWith('*** Begin Patch')) return patchCounts(input);
  let args;
  try {
    args = JSON.parse(input);
  } catch {
    return {};
  }
  if (typeof args === 'string') return args.startsWith('*** Begin Patch') ? patchCounts(args) : {};
  if (!args || typeof args !== 'object') return {};
  const patch = [args.input, args.patch].find(value => typeof value === 'string' && value.startsWith('*** Begin Patch'));
  if (patch) return patchCounts(patch);
  if (/^(edit|str_replace|str_replace_editor|search_replace|edit_file)$/i.test(tool)) {
    return {added: lineCount(args.new_string ?? args.new_str), removed: lineCount(args.old_string ?? args.old_str)};
  }
  if (/^multi_?edit$/i.test(tool) && Array.isArray(args.edits)) {
    return args.edits.reduce((sum, edit) => ({added: sum.added + lineCount(edit?.new_string),
      removed: sum.removed + lineCount(edit?.old_string)}), {added: 0, removed: 0});
  }
  if (/^(write|write_file|create_file)$/i.test(tool)) return {added: lineCount(args.content ?? args.contents ?? args.file_text)};
  return {};
}

// ── A run of tool calls folded into one row (T-macxn), by the dashboard's
// rules (imprint/ui/src/components/conversation/tool-runs.ts) ──

/** The fewest tool calls in a row that fold into one summary; fewer stay plain rows. */
export const RUN_FOLDS_AT = 3;

/** The kind a summary counts a call under (as the dashboard's stepKind): what
 * the tool does, or the tool's own name (an MCP tool's last part). */
export function toolKind(tool) {
  if (!tool) return 'Context';
  const kind = {todo: 'Todo', file: 'Read', edit: 'Edit', terminal: 'Shell', search: 'Search', globe: 'Web', bot: 'Agent'}[toolIcon(tool)];
  return kind ?? tool.split('__').pop() ?? tool;
}

const isToolRow = row => row.type === 'entry' && (row.entry.kind === 'tool' || row.entry.kind === 'context');
const failedRow = row => row.entry.kind === 'tool' && !row.entry.no_result && !!row.result?.error;

/** What a folded run says: its calls, how many of each kind (most first), the lines they changed and how many failed. */
export function summarize(run) {
  const kinds = new Map();
  let added = 0;
  let removed = 0;
  for (const {entry} of run) {
    const kind = toolKind(entry.kind === 'context' ? undefined : entry.tool);
    kinds.set(kind, (kinds.get(kind) ?? 0) + 1);
    if (entry.kind === 'tool') {
      const counts = diffCounts(entry.tool, entry.input);
      added += counts.added ?? 0;
      removed += counts.removed ?? 0;
    }
  }
  return {count: run.length, kinds: [...kinds].map(([kind, count]) => ({kind, count})).sort((a, b) => b.count - a.count),
    added, removed, failed: run.filter(failedRow).length};
}

/** The rows as the page shows them: each run of RUN_FOLDS_AT or more tool
 * calls with nothing between them as one {type: 'run'}, the rest as they are.
 * A run keeps its first call's key while it grows; `shown` are the calls that
 * stay in view while it is folded: every failed one, and the newest while the
 * run ends the conversation, so it still grows. */
export function groupRows(shown) {
  const parts = [];
  let i = 0;
  while (i < shown.length) {
    if (!isToolRow(shown[i])) {
      parts.push({type: 'row', row: shown[i]});
      i += 1;
      continue;
    }
    const start = i;
    while (i < shown.length && isToolRow(shown[i])) i += 1;
    const run = shown.slice(start, i);
    if (run.length < RUN_FOLDS_AT) {
      for (const row of run) parts.push({type: 'row', row});
      continue;
    }
    const growing = i === shown.length;
    parts.push({type: 'run', key: `run-${run[0].entry.id}`, rows: run, summary: summarize(run),
      shown: run.filter((row, k) => failedRow(row) || (growing && k === run.length - 1))});
  }
  return parts;
}

/** "40 tool calls", "1 tool call". */
export const callCount = count => `${count} tool call${count === 1 ? '' : 's'}`;

/** The run's accessible name: "40 tool calls: Read 12, Search 9; 120 lines added, 30 removed; 1 failed". */
export function runLabel({count, kinds, added, removed, failed}) {
  return [`${callCount(count)}: ${kinds.map(k => `${k.kind} ${k.count}`).join(', ')}`,
    added || removed ? `${added} ${added === 1 ? 'line' : 'lines'} added, ${removed} removed` : '',
    failed ? `${failed} failed` : ''].filter(Boolean).join('; ');
}
