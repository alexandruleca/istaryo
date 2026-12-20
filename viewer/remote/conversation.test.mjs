// The controller page's conversation rows look like the dashboard's
// (imprint/ui/src/components/conversation): the same icons by tool name and
// the same diff counts read from a call's input.
import assert from 'node:assert/strict';
import {test} from 'node:test';
import {ICONS, diffCounts, toolIcon} from './remote-conversation.mjs';

test('a tool name picks the dashboard icon, and every picked icon is drawn', () => {
  const picked = {Read: 'file', Edit: 'edit', MultiEdit: 'edit', Write: 'edit', apply_patch: 'edit', Bash: 'terminal',
    exec_command: 'terminal', Grep: 'search', Glob: 'search', WebFetch: 'globe', Task: 'bot', TodoWrite: 'todo', list_dir: 'search', ls: 'search',
    mcp__imprint__search: 'search', SomethingElse: 'wrench'};
  for (const [tool, icon] of Object.entries(picked)) assert.equal(toolIcon(tool), icon, tool);
  assert.equal(toolIcon(undefined), 'context');
  for (const icon of [...Object.values(picked), 'context', 'chevron', 'up', 'shield', 'question']) {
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
