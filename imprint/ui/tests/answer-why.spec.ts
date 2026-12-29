import { test, expect, type Locator, type Page } from '@playwright/test';
import { allow, mockDecisions, NOON } from './decisions-fixtures';
import { base } from './ui-fixtures';

// The optional "Why?" beside the controls that answer an agent (ADR 0705): it never holds an answer back.

const now = Date.now() / 1000;
const prompt = { id: 'cccc000011112222', tool: 'Bash', kind: 'permission', description: null as string | null, preview: 'npm install left-pad', questions: [] as unknown[],
  suggestions: ['Always allow npm install'], created_at: now - 30, expires_at: now + 3600, session: 'c0nv1', cwd: '/srv/code/shop' };
const ask = { id: 'q1', text: 'Which tax table applies?', options: ['2025', '2026'], recommendation: 1, category: 'decision', assumed: null, assumed_at: null, until: null };

/** Needs you with one entry, answered as the API answers it. */
async function waiting(page: Page, entry: Record<string, unknown>, answer: Record<string, unknown>) {
  let rows = [{ kind: 'answer', id: 'x', task: null, title: 'Claude Code in shop', reason: 'It asks', since: now - 30, workspace: 'default', ...entry }];
  await page.route('**/api/tasks/needs-you', route => route.fulfill({ json: { workspace: 'default', rows } }));
  const answers: unknown[] = [];
  await page.route(/\/api\/(agents\/prompts|tasks)\/[^/]+\/answer$/, route => {
    answers.push(route.request().postDataJSON());
    rows = [];
    return route.fulfill({ json: answer });
  });
  await page.goto('/agents/#needs-you');
  return { answers, form: page.getByTestId(entry.question ? 'question-answer' : 'prompt-answer') };
}
const asked = (page: Page, given = {}, state = 'delivered') => waiting(page, { prompt: { ...prompt, ...given } }, { state });
const onBoard = (page: Page, answer = {}) => waiting(page, { kind: 'question', task: 'T-q1', title: 'Fix the tax table', question: ask },
  { task: { id: 'T-q1', status: 'ready' }, reopened: false, follow_up: null, decision: 'd-q1', why_kept: false, ...answer });
const why = (form: Locator) => form.getByRole('button', { name: 'Why?' });
const field = (form: Locator) => form.getByRole('textbox', { name: 'Why (optional)' });
const places = (form: Locator, names: string[]) => Promise.all(names.map(name => form.getByRole('button', { name, exact: true }).boundingBox()));

for (const width of [1280, 390]) {
  test(`at ${width}px "Why?" opens under the buttons of a request and moves none of them`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await base(page, { mode: 'advanced', tutorials: false });
    const { answers, form } = await asked(page);
    const names = ['Allow', 'Allow always', 'Deny'];
    await expect(form.getByRole('button')).toHaveText([...names, 'Why?']);
    const before = await places(form, names);
    await why(form).press('Enter');
    await expect(field(form)).toBeFocused();
    await expect(why(form)).toHaveAttribute('aria-expanded', 'true');
    await expect(field(form)).toHaveAccessibleDescription('Kept with your decision. If you deny, Claude Code reads it too.');
    expect(await places(form, names)).toEqual(before);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    // Enter in the field answers nothing: whether to allow is said by a button alone.
    await field(form).fill('It only touches the shop');
    await field(form).press('Enter');
    expect(answers).toEqual([]);
    await form.getByRole('button', { name: 'Allow', exact: true }).click();
    await expect(page.getByText('Claude Code has it.')).toBeVisible();
    expect(answers).toEqual([{ decision: 'allow', why: 'It only touches the shop' }]);
    await expect(page.getByRole('button', { name: 'Add why' })).toHaveCount(0);  // it was said
  });

  test(`at ${width}px "Why?" opens under a Board Question's controls and moves none of them`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await base(page, { mode: 'advanced', tutorials: false });
    const { answers, form } = await onBoard(page, { why_kept: true });
    const names = ['2025', '2026 (recommended)', 'Answer'];
    const before = await places(form, names);
    await why(form).click();
    expect(await places(form, names)).toEqual(before);
    await field(form).fill('The year ends in June');
    await field(form).press('Enter');
    expect(answers).toEqual([]);
    await form.getByRole('button', { name: '2025' }).click();
    await expect(page.getByText('Answered: 2025')).toBeVisible();
    expect(answers).toEqual([{ option: 1, question: 'q1', workspace: 'default', why: 'The year ends in June' }]);
    await expect(page.getByText('Your reason was not kept')).toHaveCount(0);
  });
}

test('a refusal goes at once with the reason that is open, and asks for one as before when it is not', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const { answers, form } = await asked(page);
  await why(form).click();
  await field(form).fill('Write a small helper');
  await form.getByRole('button', { name: 'Deny' }).click();
  await expect(page.getByText('Claude Code has it.')).toBeVisible();
  expect(answers).toEqual([{ decision: 'deny', why: 'Write a small helper' }]);
  await page.unrouteAll();
  await base(page, { mode: 'advanced', tutorials: false });
  const again = await asked(page);
  await page.reload();
  await again.form.getByRole('button', { name: 'Deny' }).click();
  await expect(why(again.form)).toHaveCount(0);  // its own field asks the same
  await again.form.getByPlaceholder('Why, or what to do instead (optional)').fill('Not now');
  await page.keyboard.press('Enter');
  await expect(page.getByText('Claude Code has it.')).toBeVisible();
  expect(again.answers).toEqual([{ decision: 'deny', message: 'Not now' }]);
});

test('Escape closes the field without its reason, and the answer carries none', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const { answers, form } = await asked(page);
  await why(form).click();
  await field(form).fill('Half a thought');
  await field(form).press('Escape');
  await expect(field(form)).toHaveCount(0);
  await expect(why(form)).toBeFocused();
  await form.getByRole('button', { name: 'Allow', exact: true }).click();
  await expect.poll(() => answers).toEqual([{ decision: 'allow' }]);
});

test('an agent\'s own question takes a reason with its answer', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const { answers, form } = await asked(page, { kind: 'question', tool: 'AskUserQuestion', suggestions: [], preview: null,
    questions: [{ question: 'Which colour?', header: 'Colour', multi: false, options: [{ label: 'Blue', description: '' }, { label: 'Red', description: '' }] }] });
  await form.getByRole('button', { name: 'Red' }).click();
  await why(form).click();
  await expect(field(form)).toHaveAccessibleDescription('Kept with your decision. If you decline, Claude Code reads it too.');
  await field(form).fill('It is our brand');
  await field(form).press('Enter');  // the chosen option waits for Answer
  expect(answers).toEqual([]);
  await form.getByRole('button', { name: 'Answer', exact: true }).click();
  await expect.poll(() => answers).toEqual([{ decision: 'answer', answers: [{ options: [1] }], why: 'It is our brand' }]);
});

test('an answer given without a reason offers to add one, on its own decision', async ({ page }) => {
  await mockDecisions(page, [allow(prompt.id, NOON, 'npm install left-pad'), allow('d-q1', NOON - 60, 'ls')]);
  const { form } = await asked(page);
  await form.getByRole('button', { name: 'Allow', exact: true }).click();
  await page.getByRole('button', { name: 'Add why' }).click();
  await expect(page.locator(`[data-decision="${prompt.id}"]`).getByRole('textbox', { name: 'Why you decided this' })).toBeFocused();
  const board = await onBoard(page);
  await board.form.getByRole('button', { name: '2025' }).click();
  await page.getByRole('button', { name: 'Add why' }).click();
  await expect(page.locator('[data-decision="d-q1"]').getByRole('textbox', { name: 'Why you decided this' })).toBeFocused();
});

test('nothing offers a reason that is not kept yet, or was said', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  // Its hook has not taken the answer, so no decision is kept to explain.
  const { form } = await asked(page, {}, 'waiting');
  await form.getByRole('button', { name: 'Allow', exact: true }).click();
  await expect(page.getByText('Claude Code takes it within a moment.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Add why' })).toHaveCount(0);
  const board = await onBoard(page);
  await page.reload();
  await board.form.getByRole('textbox', { name: /^Your own answer/ }).fill('Both, by the date');
  await board.form.getByRole('button', { name: 'Answer', exact: true }).click();
  await expect(page.getByText('Its next holder gets your answer.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Add why' })).toHaveCount(0);
});

test('a Board answer whose reason could not be kept says so, and stands', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const { form } = await onBoard(page);
  await why(form).click();
  await field(form).fill('The year ends in June');
  await form.getByRole('button', { name: '2025' }).click();
  await expect(page.getByText('Answered: 2025')).toBeVisible();
  await expect(page.getByText('Your answer was given. You can add why on the Decisions page.')).toBeVisible();
});

test('a hosted client is not told, and Cursor\'s terminal call asks for no reason', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const hosted = await asked(page, { client: 'grok', hosted: 'a1b2c3d4e5f6', options: [{ name: 'Allow once', kind: 'allow_once' }, { name: 'Reject', kind: 'reject_once' }] });
  await why(hosted.form).click();
  await expect(field(hosted.form)).toHaveAccessibleDescription('Kept with your decision. Grok is not told.');
  const call = await asked(page, { client: 'cursor', terminal_allow: true, suggestions: [] });
  await page.reload();
  await expect(call.form.getByRole('button')).toHaveText(['Deny', 'Ask in the terminal now']);
});
