// The controller page's conversation rows look like the dashboard's
// (imprint/ui/src/components/conversation): the same icons by tool name and
// the same diff counts read from a call's input.
import assert from 'node:assert/strict';
import {test} from 'node:test';
import {ICONS, diffCounts, groupRows, rows, runLabel, toolIcon, toolKind} from './remote-conversation.mjs';

test('a tool name picks the dashboard icon, and every picked icon is drawn', () => {
  const picked = {Read: 'file', Edit: 'edit', MultiEdit: 'edit', Write: 'edit', apply_patch: 'edit', Bash: 'terminal',
    exec_command: 'terminal', Grep: 'search', Glob: 'search', WebFetch: 'globe', Task: 'bot', TodoWrite: 'todo', list_dir: 'search', ls: 'search',
    mcp__imprint__search: 'search', SomethingElse: 'wrench'};
  for (const [tool, icon] of Object.entries(picked)) assert.equal(toolIcon(tool), icon, tool);
  assert.equal(toolIcon(undefined), 'context');
  for (const icon of [...Object.values(picked), 'context', 'chevron', 'layers', 'up', 'shield', 'question']) {
    assert.ok(ICONS[icon]?.length, icon);
  }
});

test('diff counts come from a whole edit, write or patch, and not from a shortened input', () => {
  assert.deepEqual(diffCounts('Edit', JSON.stringify({file_path: 'a.ts', old_string: 'one', new_string: 'one\ntwo\nthree'})),
    {added: 3, removed: 1});
  assert.deepEqual(diffCounts('MultiEdit', JSON.stringify({edits: [{old_string: 'a', new_string: 'b\nc'}, {old_string: 'd\ne', new_string: ''}]})),
    {added: 2, removed: 3});
  assert.deepEqual(diffCounts('Write', JSON.stringify({file_path: 'b.ts', content: 'x\ny'})), {added: 2});
  const patch = '*** Begin Patch\n*** Update File: c.py\n@@\n-old\n+new\n+more\n*** End Patch';
  assert.deepEqual(diffCounts('apply_patch', patch), {added: 2, removed: 1});
  assert.deepEqual(diffCounts('apply_patch', JSON.stringify({input: patch})), {added: 2, removed: 1});
  assert.deepEqual(diffCounts('Edit', '{"file_path": "a.ts", "old_string": "x… (300 more characters)'), {});
  assert.deepEqual(diffCounts('Bash', JSON.stringify({command: 'ls'})), {});
  assert.deepEqual(diffCounts(undefined, '{}'), {});
});

// A run of tool calls folds into one row (T-macxn), by the dashboard's rules
// (imprint/ui/src/components/conversation/tool-runs.ts and its tests/tool-runs.spec.ts).

const call = (id, tool, extra = {}) => ({kind: 'tool', id, at: 1, call: id, tool, label: tool, input: '{}', ...extra});
const result = (id, error = false) => ({kind: 'result', id: `r${id}`, at: 1, call: id, text: 'ok', error});
const said = (id, text) => ({kind: 'reply', id, at: 1, text});
const shape = parts => parts.map(part => (part.type === 'run' ? `run:${part.rows.length}` : part.row.entry?.kind ?? part.row.type));

test('three or more tool calls in a row fold into one run; one or two stay plain rows', () => {
  const two = [said('a', 'Looking'), call('1', 'Read'), result('1'), call('2', 'Read'), result('2'), said('b', 'Done')];
  assert.deepEqual(shape(groupRows(rows(two, []))), ['reply', 'tool', 'tool', 'reply']);
  const three = [said('a', 'Looking'), call('1', 'Read'), result('1'), call('2', 'Grep'), result('2'),
    {kind: 'context', id: 'c', at: 1, text: 'Injected', origin: 'peer'}, said('b', 'Done')];
  const parts = groupRows(rows(three, []));
  assert.deepEqual(shape(parts), ['reply', 'run:3', 'reply']);
  assert.deepEqual(parts[1].summary.kinds, [{kind: 'Read', count: 1}, {kind: 'Search', count: 1}, {kind: 'Context', count: 1}]);
});

test('a reply or a message between tool calls ends the run', () => {
  const entries = [call('1', 'Read'), call('2', 'Read'), said('a', 'Half way'), call('3', 'Read'), call('4', 'Read'), call('5', 'Read'),
    said('b', 'Done')].map((entry, i) => ({...entry, at: i + 1}));
  assert.deepEqual(shape(groupRows(rows(entries, []))), ['tool', 'tool', 'reply', 'run:3', 'reply']);
  const message = {id: 'm1', text: 'Also check the docs', sent_at: 4.5, state: 'delivered', via: 'inbox'};
  assert.deepEqual(shape(groupRows(rows(entries, [message]))), ['tool', 'tool', 'reply', 'tool', 'message', 'tool', 'tool', 'reply']);
});

test('the summary counts kinds most first, sums the lines changed and counts the failures', () => {
  const edit = JSON.stringify({file_path: 'a.ts', old_string: 'one', new_string: 'one\ntwo\nthree'});
  const entries = [call('1', 'Read'), result('1'), call('2', 'Edit', {input: edit}), result('2'), call('3', 'Read'), result('3', true),
    call('4', 'mcp__imprint__tasks'), result('4'), said('a', 'Done')];
  const [run] = groupRows(rows(entries, [])).filter(part => part.type === 'run');
  assert.deepEqual(run.summary, {count: 4, kinds: [{kind: 'Read', count: 2}, {kind: 'Edit', count: 1}, {kind: 'tasks', count: 1}],
    added: 3, removed: 1, failed: 1});
  assert.equal(runLabel(run.summary), '4 tool calls: Read 2, Edit 1, tasks 1; 3 lines added, 1 removed; 1 failed');
  assert.deepEqual(run.shown.map(row => row.entry.id), ['3']);
  // A client that records no results has no failures.
  assert.equal(groupRows(rows([call('1', 'Read', {no_result: true}), call('2', 'Read', {no_result: true}),
    call('3', 'Read', {no_result: true})], []))[0].summary.failed, 0);
});

test('while a run ends the conversation its newest call stays in view, and the run keeps its key as it grows', () => {
  const entries = [said('a', 'Looking'), call('1', 'Read'), result('1'), call('2', 'Read'), result('2'), call('3', 'Bash')];
  const [growing] = groupRows(rows(entries, [])).filter(part => part.type === 'run');
  assert.deepEqual(growing.shown.map(row => row.entry.id), ['3']);
  const more = [...entries, result('3'), call('4', 'Read', {at: 2}), result('4', true)];
  const [grown] = groupRows(rows(more, [])).filter(part => part.type === 'run');
  assert.equal(grown.key, growing.key);
  // The newest is also the failed one: it shows once.
  assert.deepEqual(grown.shown.map(row => row.entry.id), ['4']);
  const [ended] = groupRows(rows([...more, said('b', 'Done')], [])).filter(part => part.type === 'run');
  assert.deepEqual(ended.shown.map(row => row.entry.id), ['4']);
  assert.equal(toolKind(undefined), 'Context');
  assert.equal(toolKind('exec_command'), 'Shell');
});
