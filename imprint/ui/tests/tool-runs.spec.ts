import { expect, test } from '@playwright/test';
import { agentTurns, type TrailRow } from '../src/components/conversation/agent-turns';
import { agentToolKind, groupSteps, stepKind, toolRunning, type Run, type StepPart } from '../src/components/conversation/tool-runs';
import type { ActionStep, AssistantTurn, QuestionStep, Step, ToolStep } from '../src/components/conversation/types';

// A run of tool calls folds into one row (T-macxn): the rules the conversation
// component renders, without a browser.

const read = (detail: string, extra: Partial<ActionStep> = {}): ActionStep =>
  ({ kind: 'action', id: detail, tool: 'Read', label: 'Read', detail, state: 'done', ...extra });
const edit = (detail: string, added: number, removed: number): ActionStep =>
  ({ kind: 'action', id: detail, tool: 'Edit', label: 'Edited', detail, added, removed, state: 'done' });
const search = (query: string, result?: string): ToolStep => ({ kind: 'tool', name: 'search', args: { query }, ...(result === undefined ? {} : { result }) });
const text = (words: string): Step => ({ kind: 'text', text: words });
const question = (answer?: string): QuestionStep => ({ kind: 'question', id: 'q1', question: 'Which one?', options: ['A', 'B'], allowOther: false, answer });

const runs = (parts: StepPart[]) => parts.filter((part): part is Run => part.kind === 'run');
const shape = (parts: StepPart[]) => parts.map(part => (part.kind === 'run' ? `run:${part.steps.length}` : part.step.kind));

test('three or more tool steps in a row fold into one run; one or two stay plain rows', () => {
  expect(shape(groupSteps([read('a')]))).toEqual(['action']);
  expect(shape(groupSteps([read('a'), read('b')]))).toEqual(['action', 'action']);
  expect(shape(groupSteps([read('a'), read('b'), read('c')]))).toEqual(['run:3']);
  // Istaryo's memory tools in Chat fold too, with an agent's calls alike.
  expect(shape(groupSteps([search('x', '1'), search('y', '2'), search('z', '3'), text('Found it.')]))).toEqual(['run:3', 'text']);
  // Each step keeps its place in the reply.
  const [run] = runs(groupSteps([text('First'), read('a'), read('b'), read('c')]));
  expect(run.steps.map(item => item.index)).toEqual([1, 2, 3]);
});

test('the summary counts the calls, each kind (most first) and the lines changed', () => {
  const steps: Step[] = [
    read('a'), { kind: 'action', id: 'g', tool: 'Grep', label: 'Searched', state: 'done' }, edit('b', 3, 1), read('c'),
    { kind: 'action', id: 'sh', tool: 'Bash', label: 'Ran', detail: 'npm test', state: 'done' }, edit('d', 10, 4), read('e'),
  ];
  const [run] = runs(groupSteps(steps));
  expect(run.summary).toEqual({
    count: 7, kinds: [{ kind: 'Read', count: 3 }, { kind: 'Edit', count: 2 }, { kind: 'Search', count: 1 }, { kind: 'Shell', count: 1 }],
    added: 13, removed: 5, failed: 0,
  });
});

test('a kind is named by what the tool does, across clients, or by the tool itself', () => {
  const kinds: Record<string, string> = {
    Read: 'Read', view: 'Read', Edit: 'Edit', MultiEdit: 'Edit', Write: 'Edit', apply_patch: 'Edit', Bash: 'Shell', exec_command: 'Shell',
    run_terminal_cmd: 'Shell', Grep: 'Search', Glob: 'Search', ls: 'Search', WebFetch: 'Web', Task: 'Agent', TodoWrite: 'Todo',
    mcp__imprint__search: 'Search',
  };
  for (const [tool, kind] of Object.entries(kinds)) expect(agentToolKind(tool), tool).toBe(kind);
  expect(stepKind({ kind: 'action', tool: 'mcp__imprint__tasks', label: 'Tasks' })).toBe('tasks');
  expect(stepKind({ kind: 'action', label: 'Context its client added' })).toBe('Context');
  expect(stepKind(search('x'))).toBe('Search');
  expect(stepKind({ kind: 'tool', name: 'file_chunks', args: {} })).toBe('Read');
  expect(stepKind({ kind: 'tool', name: 'something_new', args: {} })).toBe('something_new');
});

test('text or a question between tool steps ends the run, so a question is never folded away', () => {
  expect(shape(groupSteps([read('a'), read('b'), text('Now the tests.'), read('c'), read('d'), read('e')])))
    .toEqual(['action', 'action', 'text', 'run:3']);
  // A question waiting on the person stays between the runs, in view, whether the reply streams or not.
  for (const live of [false, true]) {
    const parts = groupSteps([read('a'), read('b'), read('c'), question(), read('d'), read('e'), read('f')], { live });
    expect(shape(parts)).toEqual(['run:3', 'question', 'run:3']);
  }
});

test('a failed step stays in view under its folded run', () => {
  const failed = read('missing.ts', { state: 'error', result: 'No such file' });
  const [run] = runs(groupSteps([read('a'), failed, read('b'), read('c'), text('Done.')]));
  expect(run.shown.map(item => item.step)).toEqual([failed]);
  expect(run.summary.failed).toBe(1);
});

test("a run counts Istaryo's own calls that failed, and keeps them in view, as it does an agent's", () => {
  const failed: ToolStep = { ...search('b', 'Error: the index is locked'), failed: true };
  const [run] = runs(groupSteps([search('a', '1'), failed, search('c', '3'), text('Done.')]));
  expect(run.summary.failed).toBe(1);
  expect(run.shown.map(item => item.step)).toEqual([failed]);
});

test('while a run still grows its newest step stays in view; once anything follows, it folds', () => {
  const steps: Step[] = [text('Looking.'), search('a', '1'), search('b', '2'), search('c')];
  // The reply streams (or is the last turn) and the run ends it: the newest call shows.
  const [growing] = runs(groupSteps(steps, { live: true }));
  expect(growing.shown.map(item => item.index)).toEqual([3]);
  // A finished reply, or one whose run is followed by its answer, shows only the summary.
  expect(runs(groupSteps(steps, { live: false }))[0].shown).toEqual([]);
  expect(runs(groupSteps([...steps, text('Found.')], { live: true }))[0].shown).toEqual([]);
  // A failed step and the newest both show, in order, without repeating one that is both.
  const failing = read('x', { state: 'error' });
  const [both] = runs(groupSteps([read('a'), failing, read('b'), read('c', { state: 'running' })], { live: true }));
  expect(both.shown.map(item => item.index)).toEqual([1, 3]);
  const [last] = runs(groupSteps([read('a'), read('b'), failing], { live: true }));
  expect(last.shown.map(item => item.index)).toEqual([2]);
});

test('a growing run keeps its key, so a run opened while the reply streams stays open', () => {
  const steps: Step[] = [text('Looking.'), read('a'), read('b'), read('c'), read('d'), read('e'), text('Done.')];
  const keys = [4, 5, 6, 7].map(n => runs(groupSteps(steps.slice(0, n), { live: true }))[0].key);
  expect(new Set(keys).size).toBe(1);
});

test("an agent's trail of forty tool calls between two replies is one run", () => {
  const now = 1_800_000_000;
  const rows: TrailRow[] = [
    { type: 'entry', at: now, entry: { kind: 'reply', id: 'r1', at: now, text: 'Reading the code first.' } },
    ...Array.from({ length: 40 }, (_, i): TrailRow => ({
      type: 'entry', at: now + i + 1,
      entry: { kind: 'tool', id: `t${i}`, at: now + i + 1, call: `c${i}`, tool: i % 4 === 0 ? 'Grep' : 'Read', label: 'Read', input: '{}' },
      result: { kind: 'result', id: `x${i}`, at: now + i + 1, call: `c${i}`, text: 'ok', error: i === 17 },
    })),
    { type: 'entry', at: now + 50, entry: { kind: 'reply', id: 'r2', at: now + 50, text: 'Found it.' } },
  ];
  const turns = agentTurns(rows, { client: 'Claude Code' });
  const tools = turns.find((turn): turn is AssistantTurn => turn.role === 'assistant' && turn.label === null)!;
  const parts = groupSteps(tools.steps, { live: false });
  expect(shape(parts)).toEqual(['run:40']);
  const [run] = runs(parts);
  expect(run.summary.kinds).toEqual([{ kind: 'Read', count: 30 }, { kind: 'Search', count: 10 }]);
  expect(run.shown.map(item => item.index)).toEqual([17]);
});

// A call the laptop ran for Ranyar's Ask keeps its result there (T-btq8e, ADR 0548):
// it folds and counts like any memory tool, with its end state and lines from `remote`.
test("a laptop's calls without their results fold, count their failures and lines, and run until it says they ended", () => {
  const remote = (name: string, state?: 'running' | 'done' | 'error', lines: { added?: number; removed?: number } = {}): ToolStep =>
    ({ kind: 'tool', name, args: {}, remote: { summary: name, state, ...lines } });
  const steps: Step[] = [remote('search', 'done'), remote('get_memory', 'error'), remote('read_source', 'done', { added: 3, removed: 1 }),
    remote('kg_query', 'done'), text('Friday.')];
  const [run] = runs(groupSteps(steps));
  expect(run.summary).toEqual({
    count: 4, kinds: [{ kind: 'Read', count: 2 }, { kind: 'Search', count: 1 }, { kind: 'Facts', count: 1 }], added: 3, removed: 1, failed: 1,
  });
  expect(run.shown.map(item => item.index)).toEqual([1]);
  expect(toolRunning(remote('search', 'running'))).toBe(true);
  // Done, failed, or ended without saying: no longer running, though none has a result.
  for (const state of ['done', 'error', undefined] as const) expect(toolRunning(remote('search', state))).toBe(false);
  expect(toolRunning(search('x'))).toBe(true);
  expect(toolRunning(search('x', ''))).toBe(false);
});
